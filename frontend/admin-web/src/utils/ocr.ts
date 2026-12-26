/** 图片 OCR 自动定位：在浏览器本地用 Tesseract.js 识别文字，命中敏感模式后返回遮挡区域。 */

import type { Worker } from 'tesseract.js'

export interface OcrMaskRegion {
  x: number
  y: number
  width: number
  height: number
}

export interface OcrOutcome {
  regions: OcrMaskRegion[]
  types: string[]
  text: string
}

interface Bbox {
  x0: number
  y0: number
  x1: number
  y1: number
}

interface OcrWord {
  text?: string
  bbox?: Bbox
}

interface OcrLine {
  words?: OcrWord[]
}

interface OcrParagraph {
  lines?: OcrLine[]
}

interface OcrBlock {
  paragraphs?: OcrParagraph[]
}

interface OcrPageData {
  blocks?: OcrBlock[] | null
  text?: string
}

const OCR_OPTIONS = {
  workerPath: '/tesseract/worker.min.js',
  corePath: '/tesseract/core',
  langPath: '/tesseract',
  gzip: true,
  logger: () => {},
}

const SENSITIVE_PATTERNS: Array<{ type: string; label: string; pattern: RegExp }> = [
  {
    type: 'id_card',
    label: '身份证号',
    pattern:
      /(?<![0-9A-Za-z])[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[0-9Xx](?![0-9A-Za-z])/g,
  },
  {
    type: 'phone',
    label: '手机号',
    pattern: /(?<!\d)1[3-9]\d(?:[-\s]?\d{4}){2}(?!\d)/g,
  },
  {
    type: 'email',
    label: '邮箱',
    pattern: /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g,
  },
  {
    type: 'student_no',
    label: '学号／工号',
    pattern: /(?<![0-9A-Za-z])(?:[A-Za-z]{1,4}\d{6,12}|\d{8,12})(?![0-9A-Za-z])/g,
  },
]

let workerPromise: Promise<Worker> | null = null

async function getWorker(): Promise<Worker> {
  if (!workerPromise) {
    workerPromise = (async () => {
      const { createWorker } = await import('tesseract.js')
      return createWorker('eng', 1, OCR_OPTIONS)
    })().catch((error) => {
      workerPromise = null
      throw error
    })
  }
  return workerPromise
}

function unionBbox(
  words: Array<{ start: number; end: number; bbox: Bbox }>,
  start: number,
  end: number,
): Bbox | null {
  let x0 = Number.POSITIVE_INFINITY
  let y0 = Number.POSITIVE_INFINITY
  let x1 = Number.NEGATIVE_INFINITY
  let y1 = Number.NEGATIVE_INFINITY
  for (const word of words) {
    if (word.end <= start || word.start >= end) continue
    x0 = Math.min(x0, word.bbox.x0)
    y0 = Math.min(y0, word.bbox.y0)
    x1 = Math.max(x1, word.bbox.x1)
    y1 = Math.max(y1, word.bbox.y1)
  }
  if (!Number.isFinite(x0) || !Number.isFinite(y0)) return null
  return { x0, y0, x1, y1 }
}

function clampRegion(
  bbox: Bbox,
  imageWidth: number,
  imageHeight: number,
): OcrMaskRegion | null {
  const padding = Math.max(4, Math.round(Math.min(imageWidth, imageHeight) * 0.01))
  const x0 = Math.max(0, Math.floor(bbox.x0 - padding))
  const y0 = Math.max(0, Math.floor(bbox.y0 - padding))
  const x1 = Math.min(imageWidth, Math.ceil(bbox.x1 + padding))
  const y1 = Math.min(imageHeight, Math.ceil(bbox.y1 + padding))
  const width = x1 - x0
  const height = y1 - y0
  if (width < 4 || height < 4) return null
  return { x: x0, y: y0, width, height }
}

function regionsFromPage(
  data: OcrPageData,
  imageWidth: number,
  imageHeight: number,
): OcrOutcome {
  const regions: OcrMaskRegion[] = []
  const types = new Set<string>()
  const seen = new Set<string>()
  for (const block of data.blocks ?? []) {
    for (const paragraph of block.paragraphs ?? []) {
      for (const line of paragraph.lines ?? []) {
        const words: Array<{ start: number; end: number; bbox: Bbox }> = []
        let lineText = ''
        for (const word of line.words ?? []) {
          const text = (word.text ?? '').trim()
          if (!text || !word.bbox) continue
          if (lineText) lineText += ' '
          const start = lineText.length
          lineText += text
          words.push({ start, end: lineText.length, bbox: word.bbox })
        }
        if (!lineText) continue
        const occupied: Array<[number, number]> = []
        for (const { pattern } of SENSITIVE_PATTERNS) {
          for (const match of lineText.matchAll(pattern)) {
            const start = match.index ?? 0
            const end = start + match[0].length
            if (occupied.some(([left, right]) => !(end <= left || start >= right))) {
              continue
            }
            occupied.push([start, end])
            const bbox = unionBbox(words, start, end)
            if (!bbox) continue
            const region = clampRegion(bbox, imageWidth, imageHeight)
            if (!region) continue
            const key = `${region.x}:${region.y}:${region.width}:${region.height}`
            if (seen.has(key)) continue
            seen.add(key)
            regions.push(region)
            const label =
              SENSITIVE_PATTERNS.find((item) => item.pattern === pattern)?.label ?? '敏感信息'
            types.add(label)
          }
        }
      }
    }
  }
  regions.sort((left, right) => left.y - right.y || left.x - right.x)
  return { regions, types: [...types], text: data.text ?? '' }
}

export async function recognizeSensitiveRegions(
  image: HTMLImageElement,
): Promise<OcrOutcome> {
  const worker = await getWorker()
  const result = await worker.recognize(image, {}, { text: true, blocks: true })
  return regionsFromPage(
    result.data as unknown as OcrPageData,
    image.naturalWidth,
    image.naturalHeight,
  )
}
