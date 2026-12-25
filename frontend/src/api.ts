/** Тонкий клиент к FastAPI. Ошибки приводятся к ApiError с русским сообщением. */

export class ApiError extends Error {
  status: number
  detail: unknown
  constructor(status: number, message: string, detail?: unknown) {
    super(message)
    this.status = status
    this.detail = detail
  }
}

function messageOf(detail: unknown, status: number): string {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail))
    return detail
      .map((d) =>
        d && typeof d === 'object' && 'message' in d ? String(d.message) : JSON.stringify(d),
      )
      .join('; ')
  if (detail && typeof detail === 'object' && 'message' in detail)
    return String((detail as { message: string }).message)
  return `Ошибка ${status}`
}

type Params = Record<string, string | number | boolean | null | undefined>

export function qs(params?: Params): string {
  if (!params) return ''
  const query = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === '' || v === false) continue
    query.set(k, String(v))
  }
  const s = query.toString()
  return s ? `?${s}` : ''
}

async function request<T>(
  method: string,
  url: string,
  body?: unknown,
  params?: Params,
): Promise<T> {
  const init: RequestInit = { method, headers: {} }
  if (body instanceof FormData) {
    init.body = body
  } else if (body !== undefined) {
    init.body = JSON.stringify(body)
    ;(init.headers as Record<string, string>)['Content-Type'] = 'application/json'
  }
  let res: Response
  try {
    res = await fetch(url + qs(params), init)
  } catch {
    throw new ApiError(0, 'Сервер недоступен — запущен ли run.py?')
  }
  if (res.status === 204) return undefined as T
  const text = await res.text()
  const data = text ? JSON.parse(text) : undefined
  if (!res.ok) {
    const detail = data?.detail
    throw new ApiError(res.status, messageOf(detail, res.status), detail)
  }
  return data as T
}

export const api = {
  get: <T>(url: string, params?: Params) => request<T>('GET', url, undefined, params),
  post: <T>(url: string, body?: unknown, params?: Params) => request<T>('POST', url, body, params),
  put: <T>(url: string, body?: unknown) => request<T>('PUT', url, body),
  del: <T = void>(url: string) => request<T>('DELETE', url),
}

export function downloadUrl(url: string, params?: Params): string {
  return url + qs(params)
}
