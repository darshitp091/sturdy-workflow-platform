import type { Breadcrumb, Event } from "@sentry/nextjs";

const emailPattern = /\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b/gi;
const bearerPattern = /\bBearer\s+[A-Z0-9._~+/-]+=*/gi;
const secretPattern = /\b(?:api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password|secret|token|authorization)\s*[:=]\s*[^\s,;]+/gi;
const sensitiveKeys = new Set(["authorization", "cookie", "setcookie", "password", "secret", "token", "apikey", "clientsecret"]);

function scrubText(value: string): string {
  return value
    .replace(bearerPattern, "[REDACTED CREDENTIAL]")
    .replace(secretPattern, "[REDACTED CREDENTIAL]")
    .replace(emailPattern, "[REDACTED EMAIL]")
    .slice(0, 10000);
}

function scrubValue(value: unknown, depth = 0): unknown {
  if (depth > 8) return "[TRUNCATED]";
  if (typeof value === "string") return scrubText(value);
  if (Array.isArray(value)) return value.slice(-50).map((item) => scrubValue(item, depth + 1));
  if (value && typeof value === "object") {
    return Object.fromEntries(Object.entries(value).map(([key, item]) => {
      const normalizedKey = key.toLowerCase().replace(/[^a-z]/g, "");
      return [key, sensitiveKeys.has(normalizedKey) ? "[REDACTED]" : scrubValue(item, depth + 1)];
    }));
  }
  return value;
}

function scrubUrl(value: string): string {
  return scrubText(value.split("?", 1)[0].split("#", 1)[0]);
}

export function scrubSentryEvent(event: Event): Event {
  if (event.request) {
    delete event.request.data;
    delete event.request.cookies;
    delete event.request.query_string;
    if (event.request.url) event.request.url = scrubUrl(event.request.url);
    event.request = scrubValue(event.request) as Event["request"];
  }

  event.user = undefined;
  if (event.extra) event.extra = scrubValue(event.extra) as Record<string, unknown>;
  if (event.contexts) event.contexts = scrubValue(event.contexts) as Event["contexts"];
  if (event.tags) event.tags = scrubValue(event.tags) as Record<string, string>;
  if (event.breadcrumbs) event.breadcrumbs = event.breadcrumbs.map((breadcrumb) => scrubSentryBreadcrumb(breadcrumb) ?? breadcrumb);
  if (event.message) event.message = scrubText(event.message);
  if (event.logentry?.message) event.logentry.message = scrubText(event.logentry.message);
  if (event.transaction) event.transaction = scrubText(event.transaction);

  for (const exception of event.exception?.values ?? []) {
    if (exception.value) exception.value = scrubText(exception.value);
    for (const frame of exception.stacktrace?.frames ?? []) {
      delete frame.vars;
      if (frame.abs_path) frame.abs_path = scrubUrl(frame.abs_path);
    }
  }
  return event;
}

export function scrubSentryBreadcrumb(breadcrumb: Breadcrumb): Breadcrumb | null {
  if (breadcrumb.message) breadcrumb.message = scrubText(breadcrumb.message);
  if (breadcrumb.data) breadcrumb.data = scrubValue(breadcrumb.data) as Record<string, unknown>;
  if (breadcrumb.category) breadcrumb.category = scrubText(breadcrumb.category);
  return breadcrumb;
}