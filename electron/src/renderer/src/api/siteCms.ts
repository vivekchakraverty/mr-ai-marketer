import { request, type PostInput } from './blogPublisher'

export interface SiteFile {
  name: string
  path: string
  size: number | null
  modified: string | null
  url: string
}

export interface SiteFolder {
  folder: string
  folders: { name: string; path: string }[]
  pages: SiteFile[]
  images: SiteFile[]
}

/** A post in the list the site itself keeps. */
export interface SitePost {
  page_id: string
  slug: string
  title: string
  excerpt: string
  date: string
  path: string
  url: string
  /** Missing when it was published from another computer, which has the text it was made from. */
  post_id: string | null
}

export interface SitePage {
  path: string
  url: string
  /** Sent back on saving, so that a change somebody else made in the meantime is noticed. */
  version: string
  html: string
  page_id: string | null
}

export interface PageOutline {
  html: string
  title: string
  description: string
  image: string
  texts: { tag: string; rich: boolean; text: string }[]
  images: { src: string; alt: string }[]
}

export interface PageEdits {
  title?: string
  description?: string
  image?: string
  texts?: Record<number, string>
  images?: Record<number, { src?: string; alt?: string }>
}

export interface SiteChange {
  id: string
  label: string
  created_at: string
  files: string[]
}

async function json<T>(path: string, method?: string, body?: unknown): Promise<T> {
  return (await request(`/site-cms${path}`, method, body)).json() as Promise<T>
}

const at = (siteId: string, rest: string): string => `/sites/${siteId}${rest}`
const query = (values: Record<string, string>): string => `?${new URLSearchParams(values)}`

export const siteCmsApi = {
  files: (siteId: string, folder: string): Promise<SiteFolder> => json(at(siteId, `/files${query({ folder })}`)),

  posts: async (siteId: string): Promise<SitePost[]> =>
    (await json<{ posts: SitePost[] }>(at(siteId, '/posts'))).posts,
  deletePost: async (siteId: string, pageId: string): Promise<string> =>
    (await json<{ notice: string }>(at(siteId, `/posts/${encodeURIComponent(pageId)}`), 'DELETE')).notice,
  previewPost: async (siteId: string, post: PostInput): Promise<string> =>
    (await json<{ html: string }>(at(siteId, '/preview'), 'POST', post)).html,

  page: (siteId: string, path: string): Promise<SitePage> => json(at(siteId, `/page${query({ path })}`)),
  starter: async (siteId: string): Promise<string> => (await json<{ html: string }>(at(siteId, '/starter'))).html,
  savePage: (
    siteId: string,
    page: { path: string; html: string; version?: string }
  ): Promise<{ path: string; url: string; version: string; notice: string }> => json(at(siteId, '/page'), 'PUT', page),
  deletePage: (siteId: string, path: string, version: string): Promise<void> =>
    json(at(siteId, `/page${query({ path, version })}`), 'DELETE'),

  /** Applies edits to a page's source and says what can be edited in the result. Saves nothing. */
  edit: (html: string, edits: PageEdits = {}): Promise<PageOutline> => json('/edit', 'POST', { html, ...edits }),

  addLocalImage: async (file: File): Promise<string> => {
    const form = new FormData()
    form.append('file', file)
    return (await json<{ url: string }>('/images', 'POST', form)).url
  },
  addSiteImage: (siteId: string, folder: string, file: File): Promise<{ path: string; url: string }> => {
    const form = new FormData()
    form.append('file', file)
    form.append('folder', folder)
    return json(at(siteId, '/images'), 'POST', form)
  },
  deleteImage: (siteId: string, path: string): Promise<void> => json(at(siteId, `/images${query({ path })}`), 'DELETE'),

  history: async (siteId: string): Promise<SiteChange[]> =>
    (await json<{ changes: SiteChange[] }>(at(siteId, '/history'))).changes,
  restore: async (siteId: string, changeId: string): Promise<string> =>
    (await json<{ notice: string }>(at(siteId, `/history/${changeId}/restore`), 'POST')).notice
}
