import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  AlertCircle,
  FolderOpen,
  ImagePlus,
  Loader2,
  Sparkles,
  Trash2,
  Upload,
  X,
} from 'lucide-react'
import DisclaimerBanner from '../components/DisclaimerBanner'
import { useToast } from '../components/ToastContext'
import api, {
  analyzeBatch,
  getDatasetSamples,
  getImageUrl,
  uploadBatch,
} from '../services/api'

const ACCEPTED_EXTS = [
  '.png',
  '.jpg',
  '.jpeg',
  '.bmp',
  '.tif',
  '.tiff',
  '.dcm',
  '.dicom',
  '.nii',
  '.nii.gz',
  '.zip',
]
const MAX_FILES = 50
const MAX_SINGLE_MB = 10

function detectExt(filename) {
  const lower = filename.toLowerCase()
  if (lower.endsWith('.nii.gz')) return '.nii.gz'
  const idx = lower.lastIndexOf('.')
  return idx >= 0 ? lower.slice(idx) : ''
}

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

export default function UploadPage() {
  const navigate = useNavigate()
  const { showToast } = useToast()
  const fileInputRef = useRef(null)
  const folderInputRef = useRef(null)

  const [dragActive, setDragActive] = useState(false)
  const [selectedFiles, setSelectedFiles] = useState([]) // [{ id, file, previewUrl, isImage }]
  const [sessionName, setSessionName] = useState('')
  const [validationMsg, setValidationMsg] = useState('')
  const [apiError, setApiError] = useState('')
  const [phase, setPhase] = useState('idle') // idle | uploading | analyzing
  const [uploadPct, setUploadPct] = useState(0)
  const [samples, setSamples] = useState([])
  const [loadingSamples, setLoadingSamples] = useState(false)

  useEffect(() => {
    getDatasetSamples()
      .then((res) => setSamples(res.samples || []))
      .catch(() => setSamples([]))
  }, [])

  // Cleanup preview object URLs on unmount
  useEffect(() => {
    return () => {
      selectedFiles.forEach((entry) => {
        if (entry.previewUrl) URL.revokeObjectURL(entry.previewUrl)
      })
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const totalSize = useMemo(
    () => selectedFiles.reduce((sum, e) => sum + e.file.size, 0),
    [selectedFiles]
  )

  function addFiles(fileList) {
    setApiError('')
    setValidationMsg('')
    const incoming = Array.from(fileList || [])
    if (incoming.length === 0) return

    const existingKeys = new Set(
      selectedFiles.map((e) => `${e.file.name}:${e.file.size}:${e.file.lastModified}`)
    )
    const nextEntries = []
    const skipped = []

    for (const file of incoming) {
      if (selectedFiles.length + nextEntries.length >= MAX_FILES) {
        skipped.push(`Max ${MAX_FILES} files limit reached`)
        break
      }
      const ext = detectExt(file.name)
      if (!ACCEPTED_EXTS.includes(ext)) {
        skipped.push(`${file.name} (unsupported)`)
        continue
      }
      if (file.size === 0) {
        skipped.push(`${file.name} (empty)`)
        continue
      }
      if (file.size > MAX_SINGLE_MB * 1024 * 1024 && ext !== '.zip' && !ext.startsWith('.nii')) {
        skipped.push(`${file.name} (> ${MAX_SINGLE_MB} MB)`)
        continue
      }
      const key = `${file.name}:${file.size}:${file.lastModified}`
      if (existingKeys.has(key)) {
        skipped.push(`${file.name} (duplicate)`)
        continue
      }
      existingKeys.add(key)

      const isImage = ['.png', '.jpg', '.jpeg', '.bmp', '.tif', '.tiff'].includes(ext)
      nextEntries.push({
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`,
        file,
        isImage,
        previewUrl: isImage ? URL.createObjectURL(file) : null,
      })
    }

    if (nextEntries.length > 0) {
      setSelectedFiles((prev) => [...prev, ...nextEntries])
    }
    if (skipped.length > 0) {
      setValidationMsg(`Skipped ${skipped.length} item(s): ${skipped.slice(0, 4).join(', ')}${skipped.length > 4 ? '…' : ''}`)
    }
  }

  function removeOne(id) {
    setSelectedFiles((prev) => {
      const target = prev.find((e) => e.id === id)
      if (target?.previewUrl) URL.revokeObjectURL(target.previewUrl)
      return prev.filter((e) => e.id !== id)
    })
  }

  function clearAll() {
    selectedFiles.forEach((e) => {
      if (e.previewUrl) URL.revokeObjectURL(e.previewUrl)
    })
    setSelectedFiles([])
    setValidationMsg('')
    setApiError('')
  }

  async function handleLoadSample(sample) {
    try {
      const resp = await api.get(getImageUrl(sample.preview_url), { responseType: 'blob' })
      const file = new File([resp.data], sample.filename, {
        type: resp.data.type || 'image/jpeg',
      })
      addFiles([file])
      showToast(`Added ${sample.filename} to batch.`, 'info')
    } catch {
      showToast('Could not load held-out sample image.', 'error')
    }
  }

  async function handleLoadAllSamples() {
    setLoadingSamples(true)
    try {
      const loaded = []
      for (const s of samples) {
        const resp = await api.get(getImageUrl(s.preview_url), { responseType: 'blob' })
        loaded.push(new File([resp.data], s.filename, { type: resp.data.type || 'image/jpeg' }))
      }
      addFiles(loaded)
      showToast(`Loaded ${loaded.length} unseen test images for batch demo.`, 'success')
    } catch {
      showToast('Failed to load demo samples.', 'error')
    } finally {
      setLoadingSamples(false)
    }
  }

  async function handleAnalyze() {
    if (selectedFiles.length === 0) return
    setApiError('')
    setPhase('uploading')
    setUploadPct(0)

    try {
      const files = selectedFiles.map((e) => e.file)
      const uploaded = await uploadBatch(files, sessionName, (evt) => {
        if (evt.total) setUploadPct(Math.round((evt.loaded * 100) / evt.total))
      })
      setUploadPct(100)
      setPhase('analyzing')
      const analyzed = await analyzeBatch(uploaded.id)
      showToast(
        `Analyzed ${analyzed.analyzed_count} MRI image(s) in ${analyzed.processing_duration_seconds ?? '—'}s.`,
        'success'
      )
      navigate(`/viewer/${analyzed.id}`)
    } catch (err) {
      setApiError(err?.response?.data?.detail || err?.message || 'Batch upload or analysis failed.')
      setPhase('idle')
    }
  }

  const busy = phase !== 'idle'

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-navy-900">New MRI Analysis</h1>
        <p className="mt-1 text-sm text-navy-600">
          Upload a single image, select <strong>multiple images (up to {MAX_FILES})</strong>, choose
          a folder, or upload a ZIP / DICOM / NIfTI file. Unrelated images are analyzed as an{' '}
          <strong>MRI Image Batch</strong> — never fabricated into fake slices.
        </p>
      </div>

      <DisclaimerBanner compact />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2 space-y-4">
          {/* Session Name */}
          <div className="card p-4">
            <label htmlFor="session-name" className="block text-xs font-semibold text-navy-700 mb-1.5">
              Analysis Session Name (Optional)
            </label>
            <input
              id="session-name"
              type="text"
              value={sessionName}
              onChange={(e) => setSessionName(e.target.value)}
              placeholder="e.g., Hackathon Demo Batch — Unseen Test Images"
              disabled={busy}
              className="w-full rounded-xl border border-navy-200 bg-white px-3.5 py-2 text-sm text-navy-900 focus:border-clinical-500 focus:outline-none focus:ring-2 focus:ring-clinical-200"
            />
          </div>

          {/* Dropzone */}
          <div
            onDragEnter={(e) => {
              e.preventDefault()
              setDragActive(true)
            }}
            onDragOver={(e) => {
              e.preventDefault()
              setDragActive(true)
            }}
            onDragLeave={(e) => {
              e.preventDefault()
              setDragActive(false)
            }}
            onDrop={(e) => {
              e.preventDefault()
              e.stopPropagation()
              setDragActive(false)
              addFiles(e.dataTransfer?.files)
            }}
            className={`card border-2 border-dashed p-8 text-center transition-all ${
              dragActive
                ? 'border-clinical-500 bg-clinical-50/70'
                : 'border-navy-200 bg-white hover:border-clinical-400'
            }`}
          >
            <input
              ref={fileInputRef}
              type="file"
              multiple
              className="hidden"
              accept={ACCEPTED_EXTS.join(',')}
              onChange={(e) => {
                addFiles(e.target.files)
                e.target.value = ''
              }}
            />
            <input
              ref={folderInputRef}
              type="file"
              multiple
              webkitdirectory=""
              className="hidden"
              onChange={(e) => {
                addFiles(e.target.files)
                e.target.value = ''
              }}
            />

            <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-clinical-50 text-clinical-600 ring-1 ring-clinical-200">
              <Upload className="h-7 w-7" aria-hidden="true" />
            </div>
            <h2 className="mt-3 text-base font-bold text-navy-900">
              Drag &amp; drop one or multiple MRI images here
            </h2>
            <p className="mt-1 text-xs text-navy-500">
              Supports JPG, JPEG, PNG, BMP, TIFF, DICOM (.dcm), NIfTI (.nii/.nii.gz), and ZIP
              archives (max {MAX_FILES} images, {MAX_SINGLE_MB} MB per image)
            </p>
            <div className="mt-4 flex flex-wrap justify-center gap-2.5">
              <button
                type="button"
                disabled={busy}
                onClick={() => fileInputRef.current?.click()}
                className="btn-primary text-xs"
              >
                <ImagePlus className="h-4 w-4" aria-hidden="true" />
                Select Images / ZIP
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => folderInputRef.current?.click()}
                className="btn-secondary text-xs"
              >
                <FolderOpen className="h-4 w-4" aria-hidden="true" />
                Select Folder
              </button>
            </div>
          </div>

          {validationMsg && (
            <div className="flex items-start gap-2 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
              <span>{validationMsg}</span>
            </div>
          )}

          {apiError && (
            <div role="alert" className="flex items-start gap-2 rounded-2xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{apiError}</span>
            </div>
          )}

          {/* Selected Files Preview Grid */}
          {selectedFiles.length > 0 && (
            <div className="card p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-bold text-navy-900">
                    Selected Files: {selectedFiles.length} / {MAX_FILES}
                  </h3>
                  <p className="text-xs text-navy-500">
                    Total size: {formatBytes(totalSize)} · SHA-256 duplicates are skipped on upload
                  </p>
                </div>
                <button
                  type="button"
                  disabled={busy}
                  onClick={clearAll}
                  className="btn-secondary text-xs text-red-700 border-red-200 hover:bg-red-50"
                >
                  <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                  Clear All
                </button>
              </div>

              <div className="grid max-h-[340px] grid-cols-2 gap-3 overflow-y-auto pr-1 sm:grid-cols-4 md:grid-cols-5">
                {selectedFiles.map((entry) => (
                  <div
                    key={entry.id}
                    className="group relative overflow-hidden rounded-xl border border-navy-100 bg-navy-50/40"
                  >
                    <div className="aspect-square bg-navy-950 flex items-center justify-center">
                      {entry.previewUrl ? (
                        <img
                          src={entry.previewUrl}
                          alt={entry.file.name}
                          className="h-full w-full object-cover"
                        />
                      ) : (
                        <span className="px-2 text-center text-[10px] font-semibold uppercase text-sky-200">
                          {detectExt(entry.file.name)}
                        </span>
                      )}
                    </div>
                    <p className="truncate px-2 py-1.5 text-[10px] font-medium text-navy-700">
                      {entry.file.name}
                    </p>
                    {!busy && (
                      <button
                        type="button"
                        onClick={() => removeOne(entry.id)}
                        className="absolute right-1 top-1 rounded-full bg-navy-950/80 p-1 text-white opacity-90 hover:bg-red-600"
                        aria-label={`Remove ${entry.file.name}`}
                      >
                        <X className="h-3 w-3" />
                      </button>
                    )}
                  </div>
                ))}
              </div>

              {busy && (
                <div className="space-y-2 pt-2">
                  <div className="flex items-center justify-between text-xs font-medium text-navy-700">
                    <span className="inline-flex items-center gap-2">
                      <Loader2 className="h-3.5 w-3.5 animate-spin text-clinical-600" />
                      {phase === 'uploading'
                        ? `Uploading & validating ${selectedFiles.length} file(s)... ${uploadPct}%`
                        : 'Running batched PyTorch inference & Grad-CAM...'}
                    </span>
                    <span>{phase === 'uploading' ? `${uploadPct}%` : 'Processing'}</span>
                  </div>
                  <div className="h-2.5 w-full overflow-hidden rounded-full bg-navy-100">
                    <div
                      className={`h-full rounded-full bg-clinical-600 transition-all duration-300 ${
                        phase === 'analyzing' ? 'w-full animate-pulse' : ''
                      }`}
                      style={
                        phase === 'uploading' ? { width: `${Math.max(uploadPct, 5)}%` } : undefined
                      }
                    />
                  </div>
                </div>
              )}

              <div className="flex justify-end gap-3 pt-1">
                <button
                  type="button"
                  disabled={busy}
                  onClick={handleAnalyze}
                  className="btn-primary"
                >
                  {busy ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Analyzing Batch...
                    </>
                  ) : (
                    <>
                      <Sparkles className="h-4 w-4" aria-hidden="true" />
                      Analyze {selectedFiles.length} MRI File{selectedFiles.length > 1 ? 's' : ''}
                    </>
                  )}
                </button>
              </div>
            </div>
          )}
        </div>

        {/* Unseen Test Demo Samples */}
        <div className="space-y-4">
          <div className="card p-5 space-y-3">
            <h3 className="text-sm font-bold text-navy-900">Safety &amp; Ordering Notes</h3>
            <ul className="list-disc pl-4 space-y-1.5 text-xs text-navy-600 leading-relaxed">
              <li>Files are saved in private backend storage accessible only to your account.</li>
              <li>Exact duplicate images are detected via SHA-256 and skipped automatically.</li>
              <li>ZIP extraction blocks path traversal, oversized archives, and unsupported types.</li>
              <li>Multiple unrelated JPGs are labeled as an <strong>MRI Image Batch</strong>.</li>
            </ul>
          </div>

          {samples.length > 0 && (
            <div className="card p-5 space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h3 className="text-sm font-bold text-navy-900">Held-Out Test Samples</h3>
                  <p className="text-[11px] text-navy-500">
                    Unseen images from the test split (never used in training).
                  </p>
                </div>
                <button
                  type="button"
                  disabled={busy || loadingSamples}
                  onClick={handleLoadAllSamples}
                  className="rounded-lg bg-clinical-50 border border-clinical-200 px-2.5 py-1 text-[11px] font-semibold text-clinical-700 hover:bg-clinical-100 whitespace-nowrap"
                >
                  {loadingSamples ? 'Loading...' : 'Add All'}
                </button>
              </div>

              <div className="grid grid-cols-2 gap-2">
                {samples.map((s) => (
                  <button
                    key={s.sample_id}
                    type="button"
                    disabled={busy}
                    onClick={() => handleLoadSample(s)}
                    className="group overflow-hidden rounded-xl border border-navy-100 bg-navy-50/40 text-left transition hover:border-clinical-300"
                  >
                    <p className="truncate px-2 py-2 text-[11px] font-medium text-navy-800 group-hover:text-clinical-700">
                      + {s.filename}
                    </p>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
