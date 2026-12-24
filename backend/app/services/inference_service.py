"""PyTorch Brain MRI classification (batched & single-image) and Grad-CAM explanation service."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

import matplotlib
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image
from torchvision import models, transforms

from app.config import (
    TRAINED_MODELS_DIR,
    UNCERTAIN_HIGH,
    UNCERTAIN_LOW,
)

MODEL_WEIGHTS_PATH = TRAINED_MODELS_DIR / "brain_mri_model.pt"
MODEL_METADATA_PATH = TRAINED_MODELS_DIR / "model_metadata.json"

NEGATIVE_CLASS_NAMES = {"notumor", "no_tumor", "normal", "healthy", "negative"}

STATUS_ABNORMAL = "Potentially Abnormal"
STATUS_UNCERTAIN = "Uncertain"
STATUS_NOT_FLAGGED = "Not Flagged"
STATUS_FAILED = "Analysis Failed"


class SimpleMRICNN(nn.Module):
    """Lightweight CNN matching the saved trained checkpoint."""

    def __init__(self, num_classes: int) -> None:
        super().__init__()
        self.features = nn.Sequential(
            nn.Conv2d(3, 32, kernel_size=3, padding=1),
            nn.BatchNorm2d(32),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(2),
            nn.Conv2d(32, 64, kernel_size=3, padding=1),
            nn.BatchNorm2d(64),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(2),
            nn.Conv2d(64, 128, kernel_size=3, padding=1),
            nn.BatchNorm2d(128),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(2),
            nn.Conv2d(128, 256, kernel_size=3, padding=1),
            nn.BatchNorm2d(256),
            nn.ReLU(inplace=True),
        )
        self.pool = nn.AdaptiveAvgPool2d((1, 1))
        self.classifier = nn.Sequential(
            nn.Dropout(0.35),
            nn.Linear(256, num_classes),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.features(x)
        x = self.pool(x).flatten(1)
        return self.classifier(x)


def build_model(architecture: str, num_classes: int, pretrained: bool = False) -> tuple[nn.Module, bool]:
    arch = architecture.lower()
    if arch == "resnet50":
        weights = models.ResNet50_Weights.DEFAULT if pretrained else None
        try:
            model = models.resnet50(weights=weights)
            used_pretrained = weights is not None
        except Exception:
            model = models.resnet50(weights=None)
            used_pretrained = False
        model.fc = nn.Sequential(
            nn.Dropout(0.3),
            nn.Linear(model.fc.in_features, num_classes),
        )
        return model, used_pretrained

    if arch == "resnet18":
        weights = models.ResNet18_Weights.DEFAULT if pretrained else None
        try:
            model = models.resnet18(weights=weights)
            used_pretrained = weights is not None
        except Exception:
            model = models.resnet18(weights=None)
            used_pretrained = False
        model.fc = nn.Sequential(
            nn.Dropout(0.25),
            nn.Linear(model.fc.in_features, num_classes),
        )
        return model, used_pretrained

    if arch == "custom_cnn":
        return SimpleMRICNN(num_classes=num_classes), False

    raise ValueError(f"Unsupported architecture: {architecture}")


def get_target_conv_layer(model: nn.Module, architecture: str) -> Optional[nn.Module]:
    arch = architecture.lower()
    if arch in ("resnet50", "resnet18") and hasattr(model, "layer4"):
        return model.layer4[-1]
    if arch == "custom_cnn" and hasattr(model, "features"):
        return model.features[-3]
    return None


def get_eval_transform(image_size: int = 224) -> transforms.Compose:
    return transforms.Compose(
        [
            transforms.Resize((image_size, image_size)),
            transforms.ToTensor(),
            transforms.Normalize(
                mean=[0.485, 0.456, 0.406],
                std=[0.229, 0.224, 0.225],
            ),
        ]
    )


def classify_prediction_status(
    predicted_class: str,
    confidence: float,
    negative_class: Optional[str],
    uncertain_high: float = UNCERTAIN_HIGH,
) -> tuple[str, bool]:
    """Return (prediction_status, requires_human_review).

    Note: softmax confidence is NOT a calibrated clinical probability.
    """
    is_negative = (
        negative_class is not None
        and predicted_class.lower() == negative_class.lower()
    )
    if confidence < uncertain_high:
        return STATUS_UNCERTAIN, True
    if is_negative:
        return STATUS_NOT_FLAGGED, False
    return STATUS_ABNORMAL, True


class MRIInferenceService:
    def __init__(self) -> None:
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.model: Optional[nn.Module] = None
        self.metadata: dict[str, Any] = {}
        self.classes: list[str] = []
        self.negative_class: Optional[str] = None
        self.image_size: int = 128
        self.transform = get_eval_transform(self.image_size)
        self.load_if_available()

    @property
    def is_loaded(self) -> bool:
        return self.model is not None and len(self.classes) > 0

    def load_if_available(self) -> bool:
        if not MODEL_WEIGHTS_PATH.exists() or not MODEL_METADATA_PATH.exists():
            return False
        try:
            metadata = json.loads(MODEL_METADATA_PATH.read_text(encoding="utf-8"))
            classes = list(metadata["classes"])
            architecture = metadata.get("architecture", "custom_cnn")
            image_size = int(metadata.get("image_size", 128))

            model, _ = build_model(architecture, num_classes=len(classes), pretrained=False)
            state_dict = torch.load(
                MODEL_WEIGHTS_PATH,
                map_location=self.device,
                weights_only=True,
            )
            model.load_state_dict(state_dict)
            model.to(self.device)
            model.eval()

            self.model = model
            self.metadata = metadata
            self.classes = classes
            self.negative_class = metadata.get("negative_class") or next(
                (c for c in classes if c.lower() in NEGATIVE_CLASS_NAMES),
                None,
            )
            self.image_size = image_size
            self.transform = get_eval_transform(image_size)
            return True
        except Exception:
            self.model = None
            return False

    def _save_gradcam_overlay(
        self,
        original_pil: Image.Image,
        input_tensor: torch.Tensor,
        target_class_idx: int,
        output_path: Path,
    ) -> bool:
        assert self.model is not None
        arch = self.metadata.get("architecture", "custom_cnn")
        target_layer = get_target_conv_layer(self.model, arch)
        if target_layer is None:
            return False

        activations: list[torch.Tensor] = []
        gradients: list[torch.Tensor] = []

        def fwd_hook(_module, _inp, out):
            activations.append(out.detach())
            if out.requires_grad:
                out.register_hook(lambda grad: gradients.append(grad.detach()))

        h_fwd = target_layer.register_forward_hook(fwd_hook)

        try:
            self.model.zero_grad(set_to_none=True)
            tensor = input_tensor.clone().detach().requires_grad_(True)
            logits = self.model(tensor)
            score = logits[0, target_class_idx]
            score.backward()

            if not activations or not gradients:
                return False

            act = activations[0][0]
            grad = gradients[-1][0]
            weights = grad.mean(dim=(1, 2), keepdim=True)
            cam = F.relu((weights * act).sum(dim=0))
            cam_np = cam.cpu().numpy()
            if cam_np.max() <= 1e-8:
                return False
            cam_np = (cam_np - cam_np.min()) / (cam_np.max() - cam_np.min() + 1e-8)

            cam_img = Image.fromarray((cam_np * 255).astype(np.uint8)).resize(
                original_pil.size,
                resample=Image.Resampling.BILINEAR,
            )
            cam_norm = np.asarray(cam_img, dtype=np.float32) / 255.0
            heatmap_rgba = matplotlib.colormaps["jet"](cam_norm)
            heatmap_rgb = (heatmap_rgba[:, :, :3] * 255).astype(np.uint8)

            orig_rgb = np.asarray(original_pil.convert("RGB"), dtype=np.float32)
            blended = np.clip(orig_rgb * 0.58 + heatmap_rgb.astype(np.float32) * 0.42, 0, 255).astype(np.uint8)

            output_path.parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(blended, mode="RGB").save(output_path, format="PNG")
            return True
        except Exception:
            return False
        finally:
            h_fwd.remove()
            self.model.zero_grad(set_to_none=True)

    def _format_result(
        self,
        probs: np.ndarray,
        rgb: Image.Image,
        input_tensor: torch.Tensor,
        gradcam_output_path: Optional[Path],
        generate_gradcam: bool,
    ) -> dict[str, Any]:
        pred_idx = int(np.argmax(probs))
        confidence = float(probs[pred_idx])
        pred_class = self.classes[pred_idx]
        prob_map = {cls: round(float(probs[i]), 4) for i, cls in enumerate(self.classes)}
        status, needs_review = classify_prediction_status(
            pred_class, confidence, self.negative_class, uncertain_high=UNCERTAIN_HIGH
        )
        gradcam_saved = False
        if generate_gradcam and gradcam_output_path is not None:
            gradcam_saved = self._save_gradcam_overlay(
                original_pil=rgb,
                input_tensor=input_tensor,
                target_class_idx=pred_idx,
                output_path=gradcam_output_path,
            )
        return {
            "predicted_class": pred_class,
            "confidence": round(confidence, 4),
            "prediction_status": status,
            "requires_human_review": needs_review,
            "processing_status": "completed",
            "probabilities": prob_map,
            "gradcam_saved": gradcam_saved,
            "error": None,
        }

    def predict_slice(
        self,
        image_path: Path,
        gradcam_output_path: Optional[Path] = None,
        generate_gradcam: bool = True,
    ) -> dict[str, Any]:
        if not self.is_loaded or self.model is None:
            raise RuntimeError("Trained model is not loaded.")

        with Image.open(image_path) as img:
            rgb = img.convert("RGB")
            input_tensor = self.transform(rgb).unsqueeze(0).to(self.device)
            with torch.no_grad():
                logits = self.model(input_tensor)
                probs = F.softmax(logits, dim=1)[0].cpu().numpy()
            return self._format_result(
                probs=probs,
                rgb=rgb,
                input_tensor=input_tensor,
                gradcam_output_path=gradcam_output_path,
                generate_gradcam=generate_gradcam,
            )

    def predict_batch(
        self,
        items: list[tuple[Path, Optional[Path]]],
        batch_size: int = 16,
        generate_gradcam: bool = True,
    ) -> list[dict[str, Any]]:
        """Efficient batched PyTorch inference with per-image fault isolation."""
        if not self.is_loaded or self.model is None:
            raise RuntimeError("Trained model is not loaded.")

        results: list[dict[str, Any]] = [
            {
                "predicted_class": None,
                "confidence": None,
                "prediction_status": STATUS_FAILED,
                "requires_human_review": True,
                "processing_status": "failed",
                "probabilities": {},
                "gradcam_saved": False,
                "error": "Pending",
            }
            for _ in items
        ]

        valid_entries: list[tuple[int, Image.Image, torch.Tensor, Optional[Path]]] = []
        for idx, (img_path, gcam_path) in enumerate(items):
            try:
                with Image.open(img_path) as img:
                    rgb = img.convert("RGB")
                    tensor = self.transform(rgb)
                valid_entries.append((idx, rgb, tensor, gcam_path))
            except Exception as exc:
                results[idx]["error"] = f"Failed to load image: {type(exc).__name__}"

        # Run forward pass in efficient chunks
        for start in range(0, len(valid_entries), batch_size):
            chunk = valid_entries[start : start + batch_size]
            batch_tensor = torch.stack([e[2] for e in chunk], dim=0).to(self.device)
            try:
                with torch.no_grad():
                    logits = self.model(batch_tensor)
                    probs_batch = F.softmax(logits, dim=1).cpu().numpy()
            except Exception as exc:
                for idx, _rgb, _t, _gp in chunk:
                    results[idx]["error"] = f"Batch inference error: {type(exc).__name__}"
                continue

            for local_i, (orig_idx, rgb, single_t, gcam_path) in enumerate(chunk):
                try:
                    results[orig_idx] = self._format_result(
                        probs=probs_batch[local_i],
                        rgb=rgb,
                        input_tensor=single_t.unsqueeze(0).to(self.device),
                        gradcam_output_path=gcam_path,
                        generate_gradcam=generate_gradcam,
                    )
                except Exception as exc:
                    results[orig_idx]["error"] = f"Post-processing error: {type(exc).__name__}"

        return results


_INSTANCE: Optional[MRIInferenceService] = None


def get_inference_service() -> MRIInferenceService:
    global _INSTANCE
    if _INSTANCE is None:
        _INSTANCE = MRIInferenceService()
    elif not _INSTANCE.is_loaded:
        _INSTANCE.load_if_available()
    return _INSTANCE
