/**
 * Sona Desktop Feedback Intake Worker.
 *
 * Accepts strictly validated JSON POST requests at `/feedback` from Sona Desktop
 * and relays them as sanitized Discord embeds via the `DISCORD_WEBHOOK_URL` secret.
 * Never logs client IP addresses, user messages, contact fields, or secrets.
 */

export const MAX_BODY_BYTES = 4096;
export const MIN_MESSAGE_LENGTH = 10;
export const MAX_MESSAGE_LENGTH = 1500;
export const MAX_CONTACT_LENGTH = 120;
export const MAX_APP_VERSION_LENGTH = 40;
export const MAX_OS_VERSION_LENGTH = 80;
export const EXPECTED_CLIENT_HEADER = 'sona-desktop';

const ALLOWED_TYPES = new Set(['bug', 'feature', 'suggestion', 'other'] as const);
type FeedbackType = 'bug' | 'feature' | 'suggestion' | 'other';

export interface FeedbackWorkerEnv {
  DISCORD_WEBHOOK_URL?: string;
}

interface ValidatedFeedback {
  type: FeedbackType;
  message: string;
  contact: string | null;
  appVersion: string;
  osVersion: string;
}

const EMBED_META: Record<FeedbackType, { label: string; color: number }> = {
  bug: { label: 'Bug Report', color: 0xef4444 },
  feature: { label: 'Feature Request', color: 0x22c55e },
  suggestion: { label: 'Suggestion', color: 0x3b82f6 },
  other: { label: 'Other', color: 0xa855f7 },
};

const DISCORD_WEBHOOK_HOSTS = new Set([
  'discord.com',
  'discordapp.com',
  'ptb.discord.com',
  'canary.discord.com',
]);

function jsonResponse(
  body: Record<string, unknown>,
  status: number,
  extraHeaders?: Record<string, string>,
): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'no-store',
      'X-Content-Type-Options': 'nosniff',
      ...extraHeaders,
    },
  });
}

function sanitizeSingleLine(value: string): string {
  return value.replace(/[\r\n\t]+/g, ' ').replace(/\s{2,}/g, ' ').trim();
}

function isValidDiscordWebhookUrl(raw: string | undefined): raw is string {
  if (!raw || typeof raw !== 'string') return false;
  try {
    const parsed = new URL(raw.trim());
    return (
      parsed.protocol === 'https:' &&
      DISCORD_WEBHOOK_HOSTS.has(parsed.hostname.toLowerCase()) &&
      parsed.pathname.startsWith('/api/webhooks/')
    );
  } catch {
    return false;
  }
}

async function readBoundedUtf8Body(
  request: Request,
  maxBytes: number,
): Promise<{ ok: true; text: string } | { ok: false; error: string }> {
  const declaredLength = request.headers.get('Content-Length');
  if (declaredLength !== null) {
    const parsed = Number(declaredLength);
    if (!Number.isFinite(parsed) || parsed < 0 || parsed > maxBytes) {
      return { ok: false, error: 'payload_too_large' };
    }
  }

  if (!request.body) {
    return { ok: false, error: 'empty_body' };
  }

  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      if (!value) continue;
      total += value.byteLength;
      if (total > maxBytes) {
        await reader.cancel();
        return { ok: false, error: 'payload_too_large' };
      }
      chunks.push(value);
    }
  } finally {
    reader.releaseLock();
  }

  if (total === 0) {
    return { ok: false, error: 'empty_body' };
  }

  const merged = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    merged.set(chunk, offset);
    offset += chunk.byteLength;
  }

  try {
    const text = new TextDecoder('utf-8', { fatal: true }).decode(merged);
    return { ok: true, text };
  } catch {
    return { ok: false, error: 'invalid_encoding' };
  }
}

export function validatePayload(
  raw: unknown,
): { ok: true; data: ValidatedFeedback } | { ok: false; error: string } {
  if (raw === null || typeof raw !== 'object' || Array.isArray(raw)) {
    return { ok: false, error: 'invalid_json_object' };
  }

  const record = raw as Record<string, unknown>;

  if (
    typeof record.type !== 'string' ||
    !ALLOWED_TYPES.has(record.type as FeedbackType)
  ) {
    return { ok: false, error: 'invalid_type' };
  }
  const type = record.type as FeedbackType;

  if (typeof record.message !== 'string') {
    return { ok: false, error: 'invalid_message' };
  }
  const message = record.message.trim();
  if (
    message.length < MIN_MESSAGE_LENGTH ||
    message.length > MAX_MESSAGE_LENGTH
  ) {
    return { ok: false, error: 'invalid_message_length' };
  }

  let contact: string | null = null;
  if (record.contact !== undefined && record.contact !== null) {
    if (typeof record.contact !== 'string') {
      return { ok: false, error: 'invalid_contact' };
    }
    const cleaned = sanitizeSingleLine(record.contact);
    if (cleaned.length > MAX_CONTACT_LENGTH) {
      return { ok: false, error: 'invalid_contact_length' };
    }
    contact = cleaned.length > 0 ? cleaned : null;
  }

  if (typeof record.appVersion !== 'string') {
    return { ok: false, error: 'invalid_app_version' };
  }
  const appVersion = sanitizeSingleLine(record.appVersion);
  if (appVersion.length === 0 || appVersion.length > MAX_APP_VERSION_LENGTH) {
    return { ok: false, error: 'invalid_app_version' };
  }

  if (typeof record.osVersion !== 'string') {
    return { ok: false, error: 'invalid_os_version' };
  }
  const osVersion = sanitizeSingleLine(record.osVersion);
  if (osVersion.length === 0 || osVersion.length > MAX_OS_VERSION_LENGTH) {
    return { ok: false, error: 'invalid_os_version' };
  }

  return {
    ok: true,
    data: { type, message, contact, appVersion, osVersion },
  };
}

export function buildDiscordPayload(feedback: ValidatedFeedback): {
  allowed_mentions: { parse: string[] };
  embeds: Array<{
    title: string;
    description: string;
    color: number;
    fields: Array<{ name: string; value: string; inline: boolean }>;
    footer: { text: string };
    timestamp: string;
  }>;
} {
  const meta = EMBED_META[feedback.type];
  const fields: Array<{ name: string; value: string; inline: boolean }> = [
    { name: 'Category', value: meta.label, inline: true },
    { name: 'App Version', value: feedback.appVersion, inline: true },
    { name: 'OS Version', value: feedback.osVersion, inline: true },
  ];

  if (feedback.contact) {
    fields.push({ name: 'Contact', value: feedback.contact, inline: false });
  }

  return {
    allowed_mentions: { parse: [] },
    embeds: [
      {
        title: `Sona Feedback — ${meta.label}`,
        description: feedback.message,
        color: meta.color,
        fields,
        footer: { text: 'Sona Desktop' },
        timestamp: new Date().toISOString(),
      },
    ],
  };
}

export async function handleFeedbackRequest(
  request: Request,
  env: FeedbackWorkerEnv,
  fetchImpl: typeof fetch = fetch,
): Promise<Response> {
  if (request.method !== 'POST') {
    return jsonResponse({ error: 'method_not_allowed' }, 405, {
      Allow: 'POST',
    });
  }

  const url = new URL(request.url);
  if (url.pathname !== '/feedback') {
    return jsonResponse({ error: 'not_found' }, 404);
  }

  const clientHeader = request.headers.get('X-Sona-Client')?.trim();
  if (clientHeader !== EXPECTED_CLIENT_HEADER) {
    return jsonResponse({ error: 'invalid_client' }, 400);
  }

  const contentType = request.headers.get('Content-Type')?.toLowerCase() ?? '';
  if (!contentType.includes('application/json')) {
    return jsonResponse({ error: 'invalid_content_type' }, 400);
  }

  const bodyResult = await readBoundedUtf8Body(request, MAX_BODY_BYTES);
  if (!bodyResult.ok) {
    return jsonResponse({ error: bodyResult.error }, 400);
  }

  let parsedJson: unknown;
  try {
    parsedJson = JSON.parse(bodyResult.text);
  } catch {
    return jsonResponse({ error: 'invalid_json' }, 400);
  }

  const validated = validatePayload(parsedJson);
  if (!validated.ok) {
    return jsonResponse({ error: validated.error }, 400);
  }

  if (!isValidDiscordWebhookUrl(env.DISCORD_WEBHOOK_URL)) {
    console.error(
      JSON.stringify({
        event: 'feedback_config_missing',
        type: validated.data.type,
      }),
    );
    return jsonResponse({ error: 'feedback_unavailable' }, 503);
  }

  const discordPayload = buildDiscordPayload(validated.data);

  try {
    const upstream = await fetchImpl(env.DISCORD_WEBHOOK_URL.trim(), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(discordPayload),
      signal: AbortSignal.timeout(10_000),
    });

    await upstream.body?.cancel();

    if (!upstream.ok) {
      console.error(
        JSON.stringify({
          event: 'feedback_upstream_error',
          type: validated.data.type,
          status: upstream.status,
        }),
      );
      return jsonResponse({ error: 'upstream_delivery_failed' }, 502);
    }

    console.log(
      JSON.stringify({
        event: 'feedback_delivered',
        type: validated.data.type,
        appVersion: validated.data.appVersion,
      }),
    );
    return jsonResponse({ ok: true }, 200);
  } catch {
    console.error(
      JSON.stringify({
        event: 'feedback_network_error',
        type: validated.data.type,
      }),
    );
    return jsonResponse({ error: 'upstream_delivery_failed' }, 502);
  }
}

export default {
  async fetch(request: Request, env: FeedbackWorkerEnv): Promise<Response> {
    return handleFeedbackRequest(request, env);
  },
};
