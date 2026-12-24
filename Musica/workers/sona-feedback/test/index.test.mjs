import assert from 'node:assert/strict';
import test from 'node:test';
import { handleFeedbackRequest } from '../src/index.ts';

const VALID_WEBHOOK = 'https://discord.com/api/webhooks/123456789/test-token';

function makeRequest(body, overrides = {}) {
  const {
    method = 'POST',
    url = 'https://sona-feedback.example.invalid/feedback',
    headers = {
      'Content-Type': 'application/json',
      'X-Sona-Client': 'sona-desktop',
    },
  } = overrides;

  return new Request(url, {
    method,
    headers,
    body: method === 'GET' || method === 'HEAD' ? undefined : body,
  });
}

test('rejects non-POST methods with 405 and Allow header', async () => {
  const res = await handleFeedbackRequest(
    makeRequest(undefined, { method: 'GET' }),
    { DISCORD_WEBHOOK_URL: VALID_WEBHOOK },
  );
  assert.equal(res.status, 405);
  assert.equal(res.headers.get('Allow'), 'POST');
});

test('rejects unknown path with 404', async () => {
  const res = await handleFeedbackRequest(
    makeRequest(JSON.stringify({}), {
      url: 'https://sona-feedback.example.invalid/other',
    }),
    { DISCORD_WEBHOOK_URL: VALID_WEBHOOK },
  );
  assert.equal(res.status, 404);
});

test('rejects missing or wrong X-Sona-Client header with 400', async () => {
  const res = await handleFeedbackRequest(
    makeRequest(
      JSON.stringify({
        type: 'bug',
        message: 'A valid bug report message.',
        appVersion: '1.0.0',
        osVersion: 'Windows 11',
      }),
      { headers: { 'Content-Type': 'application/json' } },
    ),
    { DISCORD_WEBHOOK_URL: VALID_WEBHOOK },
  );
  assert.equal(res.status, 400);
});

test('rejects oversized body (> 4096 bytes) with 400', async () => {
  const oversized = JSON.stringify({
    type: 'bug',
    message: 'a'.repeat(5000),
    appVersion: '1.0.0',
    osVersion: 'Windows 11',
  });
  const res = await handleFeedbackRequest(makeRequest(oversized), {
    DISCORD_WEBHOOK_URL: VALID_WEBHOOK,
  });
  assert.equal(res.status, 400);
  const body = await res.json();
  assert.equal(body.error, 'payload_too_large');
});

test('rejects invalid type, short message, and overly long contact with 400', async () => {
  const badType = await handleFeedbackRequest(
    makeRequest(
      JSON.stringify({
        type: 'spam',
        message: 'Long enough feedback message.',
        appVersion: '1.0.0',
        osVersion: 'Windows 11',
      }),
    ),
    { DISCORD_WEBHOOK_URL: VALID_WEBHOOK },
  );
  assert.equal(badType.status, 400);

  const shortMsg = await handleFeedbackRequest(
    makeRequest(
      JSON.stringify({
        type: 'suggestion',
        message: '   too short ',
        appVersion: '1.0.0',
        osVersion: 'Windows 11',
      }),
    ),
    { DISCORD_WEBHOOK_URL: VALID_WEBHOOK },
  );
  assert.equal(shortMsg.status, 400);

  const longContact = await handleFeedbackRequest(
    makeRequest(
      JSON.stringify({
        type: 'other',
        message: 'Valid feedback message text.',
        contact: 'x'.repeat(121),
        appVersion: '1.0.0',
        osVersion: 'Windows 11',
      }),
    ),
    { DISCORD_WEBHOOK_URL: VALID_WEBHOOK },
  );
  assert.equal(longContact.status, 400);
});

test('returns 503 when DISCORD_WEBHOOK_URL secret is not configured', async () => {
  const res = await handleFeedbackRequest(
    makeRequest(
      JSON.stringify({
        type: 'suggestion',
        message: 'Please add crossfade duration options.',
        appVersion: '1.0.0',
        osVersion: 'Windows 11',
      }),
    ),
    {},
  );
  assert.equal(res.status, 503);
});

test('forwards valid feedback as a sanitized Discord Embed and returns 200', async () => {
  let capturedUrl = '';
  let capturedPayload = null;

  const res = await handleFeedbackRequest(
    makeRequest(
      JSON.stringify({
        type: 'bug',
        message: '  Player bar freezes when resizing rapidly.  ',
        contact: '  @tester  ',
        appVersion: '1.0.0',
        osVersion: 'Windows 11',
      }),
    ),
    { DISCORD_WEBHOOK_URL: VALID_WEBHOOK },
    async (url, init) => {
      capturedUrl = String(url);
      capturedPayload = JSON.parse(String(init.body));
      return new Response(null, { status: 204 });
    },
  );

  assert.equal(res.status, 200);
  assert.equal(capturedUrl, VALID_WEBHOOK);
  assert.deepEqual(capturedPayload.allowed_mentions, { parse: [] });
  assert.equal(capturedPayload.embeds.length, 1);
  assert.equal(capturedPayload.embeds[0].title, 'Sona Feedback — Bug Report');
  assert.equal(
    capturedPayload.embeds[0].description,
    'Player bar freezes when resizing rapidly.',
  );
  assert.equal(capturedPayload.embeds[0].color, 0xef4444);
  assert.deepEqual(capturedPayload.embeds[0].fields, [
    { name: 'Category', value: 'Bug Report', inline: true },
    { name: 'App Version', value: '1.0.0', inline: true },
    { name: 'OS Version', value: 'Windows 11', inline: true },
    { name: 'Contact', value: '@tester', inline: false },
  ]);
});

test('forwards feature request category with Feature Request label and color', async () => {
  let capturedPayload = null;

  const res = await handleFeedbackRequest(
    makeRequest(
      JSON.stringify({
        type: 'feature',
        message: 'Add keyboard shortcut for opening lyrics drawer.',
        appVersion: '1.0.0',
        osVersion: 'Windows 11',
      }),
    ),
    { DISCORD_WEBHOOK_URL: VALID_WEBHOOK },
    async (_url, init) => {
      capturedPayload = JSON.parse(String(init.body));
      return new Response(null, { status: 204 });
    },
  );

  assert.equal(res.status, 200);
  assert.equal(capturedPayload.embeds[0].title, 'Sona Feedback — Feature Request');
  assert.equal(capturedPayload.embeds[0].color, 0x22c55e);
  assert.equal(capturedPayload.embeds[0].fields[0].value, 'Feature Request');
});
