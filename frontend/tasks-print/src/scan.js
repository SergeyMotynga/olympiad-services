async function decode(image, limit) {
  const { default: jsQR } = await import('jsqr')
  const canvas = document.createElement('canvas')
  const scale = Math.min(1, limit / Math.max(image.width, image.height))
  canvas.width = Math.max(1, Math.round(image.width * scale))
  canvas.height = Math.max(1, Math.round(image.height * scale))
  const context = canvas.getContext('2d')
  context.drawImage(image, 0, 0, canvas.width, canvas.height)
  const { data, width, height } = context.getImageData(0, 0, canvas.width, canvas.height)
  return { canvas, qr: jsQR(data, width, height)?.data }
}

async function compress(canvas, original, qr) {
  const jpeg = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.88))
  if (!jpeg || jpeg.size >= original.size) return original
  const check = await createImageBitmap(jpeg)
  try {
    if ((await decode(check, 2200)).qr !== qr) return original
    return new File([jpeg], 'answer.jpg', { type: 'image/jpeg' })
  } finally {
    check.close()
  }
}

export async function scan(original) {
  if (!['image/png', 'image/jpeg'].includes(original.type) || original.size > 24 * 1024 * 1024) {
    throw new Error('Выберите JPEG или PNG до 24 МБ.')
  }
  const image = await createImageBitmap(original).catch(() => null)
  if (!image) throw new Error('Не удалось открыть изображение.')
  try {
    if (image.width * image.height > 48_000_000) throw new Error('Выберите фото до 48 Мп.')
    const { canvas, qr } = await decode(image, 2200)
    const file = await compress(canvas, original, qr)
    if (file.size > 8 * 1024 * 1024 || (file === original && image.width * image.height > 16_000_000)) {
      throw new Error('Сжатие не удалось. Снимите бланк крупнее или выберите меньшее фото.')
    }
    const result = { file, qr, key: crypto.randomUUID() }
    if (!qr) return result
    let sheet
    try {
      sheet = JSON.parse(qr)
    } catch {
      throw new Error('На фото посторонний QR.')
    }
    if (sheet?.version !== 1 || !sheet.set_id || !sheet.sheet_id || !sheet.team_number ||
        (!sheet.task_id && !sheet.bonus)) {
      throw new Error('Это не QR бланка игры. Выберите другое фото.')
    }
    return { ...result, sheet }
  } finally {
    image.close()
  }
}

function photoRecord(key, change) {
  return new Promise((resolve, reject) => {
    const open = indexedDB.open('olympiad-photos', 1)
    open.onupgradeneeded = () => open.result.createObjectStore('recent')
    open.onerror = () => reject(open.error)
    open.onsuccess = () => {
      const db = open.result
      const tx = db.transaction('recent', change ? 'readwrite' : 'readonly')
      const store = tx.objectStore('recent')
      const read = store.get(key)
      let value
      read.onsuccess = () => {
        try {
          value = read.result
          if (!change) return
          value = change(value)
          if (value == null) store.delete(key)
          else store.put(value, key)
        } catch (error) {
          reject(error)
          tx.abort()
        }
      }
      tx.oncomplete = () => resolve(value)
      tx.onabort = () => reject(tx.error)
      db.close()
    }
  })
}

export async function originals(accountId, file) {
  if (file === undefined) return await photoRecord(accountId) ?? []
  return photoRecord(accountId, (recent = []) => file ? [file, ...recent.slice(0, 2)] : [])
}

export function pendingSubmission(accountId, submission, key) {
  const id = ['pending', accountId]
  if (submission === undefined) return photoRecord(id)
  return photoRecord(id, current => {
    if (current && current.picked.key !== key) {
      throw new Error('В другой вкладке есть незавершённая отправка. Обновите страницу.')
    }
    return submission
  })
}
