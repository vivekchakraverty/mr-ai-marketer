import { backendUrl } from './client'

export type HtmlProtocol = 'sftp' | 'ftps' | 'ftp' | 'github'

export interface HtmlConnection {
  protocol: HtmlProtocol
  host: string
  port: number | null
  username: string
  root: string
  blogPath: string
  repo: string
  branch: string
  template: string
}

export interface BlogSite {
  id: string
  kind: 'html' | 'wordpress'
  name: string
  url: string
  /** An HTML site's connection settings, or what a WordPress site said about itself. */
  config: Partial<HtmlConnection> & { hostKey?: string; author?: string; siteTitle?: string; pluginVersion?: string }
  verifiedAt: string | null
  /** False when this computer has no password or key for the site, e.g. after restoring a backup. */
  hasSecret: boolean
}

export interface BlogPost {
  id: string
  /** The page this is a version of: the id of the post that first created it. */
  page_id: string
  site_id: string
  library_item_id: string | null
  title: string
  slug: string
  markdown: string
  excerpt: string
  cover_url: string
  cover_alt: string
  categories: string[]
  tags: string[]
  status: 'scheduled' | 'scheduled_remote' | 'publishing' | 'published' | 'failed' | 'cancelled' | 'replaced' | 'deleted'
  scheduled_at: string | null
  published_at: string | null
  remote_url: string | null
  error: string | null
  notice: string | null
  updated_at: string
}

export interface SiteInput {
  kind: BlogSite['kind']
  name: string
  url: string
  html?: HtmlConnection
  /** Blank while editing keeps the stored one. */
  secret: string
}

export interface PostInput {
  siteId: string
  title: string
  slug: string
  markdown: string
  excerpt: string
  coverUrl: string
  coverAlt: string
  categories: string[]
  tags: string[]
  libraryItemId?: string
  scheduledAt?: string
}

export interface LibraryDraft {
  id: string
  title: string
  markdown: string
  images: string[]
}

// Errors are thrown, not sent to the app-wide popup: each one belongs beside the form or the
// post it is about.
export async function request(path: string, method = 'GET', body?: unknown): Promise<Response> {
  const isForm = body instanceof FormData
  const response = await fetch(`${backendUrl}${path}`, {
    method,
    headers: {
      ...(window.api?.apiToken ? { 'X-MRAIM-Token': window.api.apiToken } : {}),
      // A form names its own type, with the boundary only the browser knows.
      ...(body === undefined || isForm ? {} : { 'Content-Type': 'application/json' })
    },
    body: body === undefined ? undefined : isForm ? body : JSON.stringify(body)
  })
  if (!response.ok) {
    const payload = (await response.json().catch(() => ({}))) as { detail?: unknown }
    throw new Error(
      typeof payload.detail === 'string'
        ? payload.detail
        : `The app could not do that (${response.status}). Check the form and try again.`
    )
  }
  return response
}

async function json<T>(path: string, method?: string, body?: unknown): Promise<T> {
  return (await request(`/blog-publisher${path}`, method, body)).json() as Promise<T>
}

/** The encrypted copy. The backend keeps its own in memory and loses it when the app closes. */
async function storeSecret(siteId: string, secret: string | null): Promise<void> {
  const { blogSiteSecrets } = await window.api.settings.getAll()
  const next = { ...blogSiteSecrets }
  if (secret === null) delete next[siteId]
  else next[siteId] = secret
  await window.api.settings.setAll({ blogSiteSecrets: next })
}

export const blogPublisherApi = {
  sites: async (): Promise<BlogSite[]> => (await json<{ sites: BlogSite[] }>('/sites')).sites,

  saveSite: async (input: SiteInput, id?: string): Promise<BlogSite> => {
    const { site } = await json<{ site: BlogSite }>(id ? `/sites/${id}` : '/sites', id ? 'PUT' : 'POST', input)
    if (input.secret.trim()) await storeSecret(site.id, input.secret)
    return site
  },

  removeSite: async (id: string): Promise<void> => {
    await json(`/sites/${id}`, 'DELETE')
    await storeSecret(id, null)
  },

  verify: (id: string): Promise<{ verified: boolean; detail: string; site: BlogSite }> =>
    json(`/sites/${id}/verify`, 'POST'),

  posts: async (): Promise<BlogPost[]> => (await json<{ posts: BlogPost[] }>('/posts')).posts,
  post: async (id: string): Promise<BlogPost> => (await json<{ post: BlogPost }>(`/posts/${id}`)).post,
  /** Publishes the changed post again, at once or at `scheduledAt`. HTML sites only. */
  editPost: async (id: string, input: PostInput): Promise<BlogPost> =>
    (await json<{ post: BlogPost }>(`/posts/${id}`, 'PUT', input)).post,
  createPost: async (input: PostInput): Promise<BlogPost> =>
    (await json<{ post: BlogPost }>('/posts', 'POST', input)).post,
  cancelPost: async (id: string): Promise<BlogPost> =>
    (await json<{ post: BlogPost }>(`/posts/${id}/cancel`, 'POST')).post,
  retryPost: async (id: string): Promise<BlogPost> =>
    (await json<{ post: BlogPost }>(`/posts/${id}/retry`, 'POST')).post,

  fromLibrary: (id: string): Promise<LibraryDraft> => json(`/library/${encodeURIComponent(id)}`),

  /** Asks where to save the bundled WordPress plugin. False if the person cancelled. */
  savePlugin: async (): Promise<boolean> => {
    const bytes = new Uint8Array(await (await request('/blog-publisher/wordpress-plugin')).arrayBuffer())
    return window.api.saveBytes('mr-ai-marketer-publisher.zip', bytes)
  }
}
