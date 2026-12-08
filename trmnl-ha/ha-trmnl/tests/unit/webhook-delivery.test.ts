/**
 * Unit tests for webhook URL redaction in webhook delivery
 *
 * Webhook URLs can carry write credentials, so they must not reach logs or
 * the stored error message of a schedule.
 *
 * @module tests/unit/webhook-delivery
 */

import { describe, it, expect, afterEach } from 'bun:test'
import {
  redactWebhookUrl,
  uploadToWebhook,
} from '../../lib/scheduler/webhook-delivery.js'

describe('redactWebhookUrl', () => {
  it('replaces every occurrence of the webhook URL', () => {
    const url = 'https://example.com/api/custom_plugins/secret-uuid'
    expect(redactWebhookUrl(`POST ${url} failed, retry ${url}`, url)).toBe(
      'POST [redacted webhook URL] failed, retry [redacted webhook URL]',
    )
  })

  it('leaves text unchanged when the URL is empty', () => {
    expect(redactWebhookUrl('some text', '')).toBe('some text')
  })
})

describe('uploadToWebhook error messages', () => {
  let server: ReturnType<typeof Bun.serve> | null = null

  afterEach(() => {
    server?.stop(true)
    server = null
  })

  it('redacts the webhook URL echoed in an error response body', async () => {
    server = Bun.serve({
      port: 0,
      fetch: (req) => new Response(`no plugin at ${req.url}`, { status: 404 }),
    })
    const webhookUrl = `http://localhost:${server.port}/api/custom_plugins/secret-uuid`

    const err = await uploadToWebhook({
      webhookUrl,
      imageBuffer: Buffer.from([1, 2, 3]),
      format: 'png',
    }).catch((e: unknown) => e)

    expect(err).toBeInstanceOf(Error)
    const { message } = err as Error
    expect(message).toStartWith('HTTP 404')
    expect(message).toContain('[redacted webhook URL]')
    expect(message).not.toContain('secret-uuid')
  })

  it('redacts the webhook URL from network errors', async () => {
    // Port 9 (discard) on localhost is closed in test environments
    const webhookUrl = 'http://127.0.0.1:9/api/custom_plugins/secret-uuid'

    const err = await uploadToWebhook({
      webhookUrl,
      imageBuffer: Buffer.from([1, 2, 3]),
      format: 'png',
    }).catch((e: unknown) => e)

    expect(err).toBeInstanceOf(Error)
    expect((err as Error).message).not.toContain('secret-uuid')
  })
})
