export async function scan(file) {
  if (!['image/png', 'image/jpeg'].includes(file.type) || file.size > 8 * 1024 * 1024) {
    throw new Error('Выберите JPEG или PNG до 8 МБ.')
  }
  const image = await createImageBitmap(file).catch(() => null)
  if (!image) throw new Error('Не удалось открыть изображение.')
  try {
    if (image.width * image.height > 16_000_000) throw new Error('Выберите фото до 16 Мп.')
    const { default: jsQR } = await import('jsqr')
    const canvas = document.createElement('canvas')
    const scale = Math.min(1, 2000 / Math.max(image.width, image.height))
    canvas.width = Math.round(image.width * scale)
    canvas.height = Math.round(image.height * scale)
    const context = canvas.getContext('2d')
    context.drawImage(image, 0, 0, canvas.width, canvas.height)
    const { data, width, height } = context.getImageData(0, 0, canvas.width, canvas.height)
    const qr = jsQR(data, width, height)?.data
    if (!qr) throw new Error('QR не читается. Снимите бланк целиком при хорошем освещении.')
    const sheet = await Promise.resolve().then(() => JSON.parse(qr)).catch(() => null)
    if (sheet?.version !== 1 || !sheet.set_id || !sheet.sheet_id || !sheet.team_number ||
        (!sheet.task_id && !sheet.bonus)) {
      throw new Error('Это не QR бланка игры. Выберите другое фото.')
    }
    return { qr, sheet, file, key: crypto.randomUUID() }
  } finally {
    image.close()
  }
}
