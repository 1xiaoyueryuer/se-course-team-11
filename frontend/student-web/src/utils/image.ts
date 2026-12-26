/** FR-04：图片上传前置压缩，保证单张不超过 1MB。 */

export const MAX_IMAGE_BYTES = 1024 * 1024
const ALLOWED_TYPES = ['image/jpeg', 'image/png']
const MAX_EDGE = 1920
const QUALITIES = [0.85, 0.75, 0.65, 0.55, 0.45, 0.35, 0.25]
const MIN_SCALE = 0.2

export class ImageCompressError extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'ImageCompressError'
  }
}

export interface CompressResult {
  file: File
  compressed: boolean
}

function loadImage(file: File): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file)
    const image = new Image()
    image.onload = () => {
      URL.revokeObjectURL(url)
      resolve(image)
    }
    image.onerror = () => {
      URL.revokeObjectURL(url)
      reject(new ImageCompressError('图片读取失败，请更换图片'))
    }
    image.src = url
  })
}

function toBlob(canvas: HTMLCanvasElement, quality: number): Promise<Blob | null> {
  return new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', quality))
}

/**
 * 原图不超过 1MB 时原样返回；超过 1MB 时逐步降低分辨率与 JPEG 质量，
 * 直到压缩后不超过 1MB。超限 PNG 含透明通道时铺白底转为 JPEG。
 */
export async function compressImage(file: File): Promise<CompressResult> {
  if (!ALLOWED_TYPES.includes(file.type)) {
    throw new ImageCompressError('仅支持 JPG／PNG 图片')
  }
  if (file.size <= MAX_IMAGE_BYTES) {
    return { file, compressed: false }
  }

  const image = await loadImage(file)
  const { naturalWidth, naturalHeight } = image
  if (!naturalWidth || !naturalHeight) {
    throw new ImageCompressError('图片内容无效，请更换图片')
  }

  const canvas = document.createElement('canvas')
  const context = canvas.getContext('2d')
  if (!context) {
    throw new ImageCompressError('浏览器不支持图片压缩，请更换更小的图片')
  }

  const initialScale = Math.min(1, MAX_EDGE / Math.max(naturalWidth, naturalHeight))
  for (let scale = initialScale; scale >= MIN_SCALE; scale *= 0.8) {
    const width = Math.max(1, Math.round(naturalWidth * scale))
    const height = Math.max(1, Math.round(naturalHeight * scale))
    canvas.width = width
    canvas.height = height
    context.fillStyle = '#ffffff'
    context.fillRect(0, 0, width, height)
    context.drawImage(image, 0, 0, width, height)
    for (const quality of QUALITIES) {
      const blob = await toBlob(canvas, quality)
      if (blob && blob.size <= MAX_IMAGE_BYTES) {
        const baseName = file.name.replace(/\.[^.]+$/, '') || 'image'
        return {
          file: new File([blob], `${baseName}.jpg`, {
            type: 'image/jpeg',
            lastModified: Date.now(),
          }),
          compressed: true,
        }
      }
    }
  }
  throw new ImageCompressError('图片压缩后仍超过 1MB，请更换更小的图片')
}
