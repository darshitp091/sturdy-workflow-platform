"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";

import { useAuth } from "@/components/auth-provider";
import { apiRequest, downloadSupportAttachment, type SupportAttachment, type Workspace, uploadSupportAttachment } from "@/lib/api";
import { SUPPORT_PREFILL_EVENT, SUPPORT_PREFILL_STORAGE_KEY } from "@/lib/support-prefill";

type SupportTicket = {
  id: string;
  workspace_id: string;
  created_by: string;
  subject: string;
  category: string;
  status: "open" | "pending" | "closed";
  priority: string;
  created_at: string;
  updated_at: string;
  last_message_at: string;
};
type SupportMessage = {
  id: string;
  author_id: string | null;
  author_type: "member" | "staff";
  body: string;
  is_internal: boolean;
  delivery_status: "not_applicable" | "pending" | "sent" | "failed";
  created_at: string;
};
type SupportOverview = { tickets: SupportTicket[]; role: string; can_manage: boolean; ai_available: boolean; email_delivery_configured: boolean };
type AIDraft = { summary: string; reply_draft: string; status: "pending_review" | "approved" | "rejected"; generated_at: string };
type TicketDetail = { ticket: SupportTicket; messages: SupportMessage[]; attachments: SupportAttachment[]; ai_draft: AIDraft | null; can_manage: boolean; ai_available: boolean; email_delivery_configured: boolean };
type TicketCreated = {
  ticket: SupportTicket;
  message: SupportMessage;
  duplicate: boolean;
  email_notifications?: { customer: string; support_inbox: string };
};

function displayDate(value: string): string {
  return new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

function requestError(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

export default function SupportPage() {
  const { accessToken } = useAuth();
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspaceId, setWorkspaceId] = useState("");
  const [tickets, setTickets] = useState<SupportTicket[]>([]);
  const [selectedTicketId, setSelectedTicketId] = useState("");
  const [ticketDetail, setTicketDetail] = useState<TicketDetail | null>(null);
  const [loadedDetailTicketId, setLoadedDetailTicketId] = useState("");
  const [role, setRole] = useState("");
  const [aiAvailable, setAiAvailable] = useState(false);
  const [emailDeliveryConfigured, setEmailDeliveryConfigured] = useState(false);
  const [workspaceLoading, setWorkspaceLoading] = useState(true);
  const [ticketLoading, setTicketLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [sending, setSending] = useState(false);
  const [generatingDraft, setGeneratingDraft] = useState(false);
  const [ticketListRevision, setTicketListRevision] = useState(0);
  const [detailRevision, setDetailRevision] = useState(0);
  const [subject, setSubject] = useState("");
  const [category, setCategory] = useState("general");
  const [newTicketMessage, setNewTicketMessage] = useState("");
  const [newAttachmentFile, setNewAttachmentFile] = useState<File | null>(null);
  const [threadAttachmentFile, setThreadAttachmentFile] = useState<File | null>(null);
  const [uploadingAttachment, setUploadingAttachment] = useState(false);
  const [replyText, setReplyText] = useState("");
  const [internalNote, setInternalNote] = useState(false);
  const [submissionId, setSubmissionId] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    const consumePrefill = () => {
      let saved: string | null;
      try {
        saved = sessionStorage.getItem(SUPPORT_PREFILL_STORAGE_KEY);
      } catch {
        return;
      }
      if (!saved) return;
      try {
        const prefill: unknown = JSON.parse(saved);
        sessionStorage.removeItem(SUPPORT_PREFILL_STORAGE_KEY);
        if (!prefill || typeof prefill !== "object") return;
        const request = prefill as { subject?: unknown; message?: unknown };
        if (typeof request.subject !== "string" || typeof request.message !== "string") return;
        setSubject(request.subject.slice(0, 160));
        setNewTicketMessage(request.message.slice(0, 10000));
        setNotice("Review this prepared request and submit it when you’re ready.");
      } catch {
        try { sessionStorage.removeItem(SUPPORT_PREFILL_STORAGE_KEY); } catch { /* browser storage may be unavailable */ }
      }
    };
    consumePrefill();
    window.addEventListener(SUPPORT_PREFILL_EVENT, consumePrefill);
    return () => window.removeEventListener(SUPPORT_PREFILL_EVENT, consumePrefill);
  }, []);

  useEffect(() => {
    if (!accessToken) return;
    let active = true;
    apiRequest<Workspace[]>("/workspaces", accessToken)
      .then((availableWorkspaces) => {
        if (!active) return;
        setWorkspaces(availableWorkspaces);
        setWorkspaceId((current) => current || availableWorkspaces[0]?.id || "");
        if (!availableWorkspaces.length) setTicketLoading(false);
      })
      .catch((requestFailure: unknown) => {
        if (active) {
          setError(requestError(requestFailure, "Could not load workspaces."));
          setTicketLoading(false);
        }
      })
      .finally(() => { if (active) setWorkspaceLoading(false); });
    return () => { active = false; };
  }, [accessToken]);

  useEffect(() => {
    if (!accessToken || !workspaceId) return;
    let active = true;
    apiRequest<SupportOverview>(`/support/tickets?workspace_id=${encodeURIComponent(workspaceId)}`, accessToken)
      .then((overview) => {
        if (!active) return;
        setTickets(overview.tickets);
        setRole(overview.role);
        setAiAvailable(overview.ai_available);
        setEmailDeliveryConfigured(overview.email_delivery_configured);
        setSelectedTicketId((current) => current && overview.tickets.some((ticket) => ticket.id === current)
          ? current
          : overview.tickets[0]?.id ?? "");
        setError("");
      })
      .catch((requestFailure: unknown) => {
        if (active) setError(requestError(requestFailure, "Could not load support tickets."));
      })
      .finally(() => { if (active) setTicketLoading(false); });
    return () => { active = false; };
  }, [accessToken, workspaceId, ticketListRevision]);

  useEffect(() => {
    if (!accessToken || !workspaceId || !selectedTicketId) return;
    let active = true;
    apiRequest<TicketDetail>(`/support/tickets/${encodeURIComponent(selectedTicketId)}?workspace_id=${encodeURIComponent(workspaceId)}`, accessToken)
      .then((detail) => {
        if (active) {
          setTicketDetail(detail);
          setLoadedDetailTicketId(selectedTicketId);
        }
      })
      .catch((requestFailure: unknown) => {
        if (active) {
          setError(requestError(requestFailure, "Could not open this support ticket."));
          setLoadedDetailTicketId(selectedTicketId);
        }
      });
    return () => { active = false; };
  }, [accessToken, workspaceId, selectedTicketId, detailRevision]);

  const canCreate = role === "owner" || role === "admin" || role === "member";
  const canManage = role === "owner" || role === "admin";
  const currentTicketDetail = ticketDetail?.ticket.id === selectedTicketId ? ticketDetail : null;
  const detailLoading = Boolean(selectedTicketId) && loadedDetailTicketId !== selectedTicketId;

  async function submitTicket(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!accessToken || !workspaceId || !canCreate || creating) return;
    const idempotencyId = submissionId || crypto.randomUUID();
    setSubmissionId(idempotencyId);
    setCreating(true);
    setError("");
    setNotice("");
    try {
      const created = await apiRequest<TicketCreated>("/support/tickets", accessToken, {
        method: "POST",
        body: JSON.stringify({
          workspace_id: workspaceId,
          submission_id: idempotencyId,
          subject,
          category,
          message: newTicketMessage,
        }),
      });
      let attachmentPending = false;
      let retryAttachment: File | null = null;
      if (newAttachmentFile) {
        try {
          await uploadSupportAttachment(created.ticket.id, workspaceId, accessToken, newAttachmentFile);
        } catch {
          attachmentPending = true;
          retryAttachment = newAttachmentFile;
        }
        setNewAttachmentFile(null);
      }
      setSubject("");
      setCategory("general");
      setNewTicketMessage("");
      setSubmissionId("");
      setSelectedTicketId(created.ticket.id);
      setThreadAttachmentFile(retryAttachment);
      setTicketLoading(true);
      setTicketListRevision((revision) => revision + 1);
      setDetailRevision((revision) => revision + 1);
      const inboxNotified = created.email_notifications?.support_inbox === "sent";
      const customerReceiptSent = created.email_notifications?.customer === "sent";
      setNotice(attachmentPending
        ? "Your request was created, but the attachment could not be added. You can retry it from the request conversation."
        : created.duplicate
        ? "This support request was already received."
        : customerReceiptSent && inboxNotified
          ? "Support request created. A receipt was emailed, and replies will appear in this ticket."
          : "Support request created. Track updates in this conversation.");
    } catch (requestFailure) {
      setError(requestError(requestFailure, "Could not create the support ticket."));
    } finally {
      setCreating(false);
    }
  }

  async function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!accessToken || !workspaceId || !selectedTicketId || sending || !replyText.trim()) return;
    setSending(true);
    setError("");
    setNotice("");
    try {
      const result = await apiRequest<{ message: SupportMessage; email_notification_sent: boolean }>(
        `/support/tickets/${encodeURIComponent(selectedTicketId)}/messages`,
        accessToken,
        {
          method: "POST",
          body: JSON.stringify({ workspace_id: workspaceId, body: replyText, internal: canManage && internalNote }),
        },
      );
      setReplyText("");
      setInternalNote(false);
      setTicketLoading(true);
      setDetailRevision((revision) => revision + 1);
      setTicketListRevision((revision) => revision + 1);
      setNotice(result.message.delivery_status === "pending"
        ? "Reply saved. Email updates are not available yet."
        : result.message.delivery_status === "failed"
          ? "Reply saved to the ticket, but its email could not be sent."
          : result.message.delivery_status === "sent"
            ? "Reply sent to the customer by email."
            : result.email_notification_sent
              ? "Message added and the support inbox was notified."
              : "Message added to the ticket.");
    } catch (requestFailure) {
      setError(requestError(requestFailure, "Could not add this message."));
    } finally {
      setSending(false);
    }
  }

  async function changeStatus(status: "open" | "pending" | "closed") {
    if (!accessToken || !workspaceId || !selectedTicketId || !canManage) return;
    setError("");
    try {
      await apiRequest(`/support/tickets/${encodeURIComponent(selectedTicketId)}/status`, accessToken, {
        method: "PATCH",
        body: JSON.stringify({ workspace_id: workspaceId, status }),
      });
      setTicketLoading(true);
      setDetailRevision((revision) => revision + 1);
      setTicketListRevision((revision) => revision + 1);
      setNotice(`Ticket marked ${status}.`);
    } catch (requestFailure) {
      setError(requestError(requestFailure, "Could not update ticket status."));
    }
  }

  async function generateAIDraft() {
    if (!accessToken || !workspaceId || !selectedTicketId || !canManage || !aiAvailable || generatingDraft) return;
    setGeneratingDraft(true);
    setError("");
    try {
      await apiRequest(`/support/tickets/${encodeURIComponent(selectedTicketId)}/ai-draft`, accessToken, {
        method: "POST",
        body: JSON.stringify({ workspace_id: workspaceId }),
      });
      setDetailRevision((revision) => revision + 1);
      setNotice("AI summary and reply draft are ready for staff review. Nothing was sent.");
    } catch (requestFailure) {
      setError(requestError(requestFailure, "Could not generate an AI draft."));
    } finally {
      setGeneratingDraft(false);
    }
  }

  async function reviewAIDraft(status: "approved" | "rejected") {
    if (!accessToken || !workspaceId || !selectedTicketId || !canManage || !ticketDetail?.ai_draft) return;
    setError("");
    try {
      const draft = await apiRequest<AIDraft>(`/support/tickets/${encodeURIComponent(selectedTicketId)}/ai-draft/review`, accessToken, {
        method: "POST",
        body: JSON.stringify({ workspace_id: workspaceId, status }),
      });
      if (status === "approved") {
        setReplyText(draft.reply_draft);
        setInternalNote(false);
        setNotice("Draft approved. Review the text and choose Send reply to post it.");
      } else {
        setNotice("AI draft rejected. No reply was sent.");
      }
      setDetailRevision((revision) => revision + 1);
    } catch (requestFailure) {
      setError(requestError(requestFailure, "Could not record the draft review."));
    }
  }

  async function attachFile(ticketId: string, file: File) {
    if (!accessToken || !workspaceId || uploadingAttachment) return;
    setUploadingAttachment(true);
    setError("");
    try {
      await uploadSupportAttachment(ticketId, workspaceId, accessToken, file);
      setThreadAttachmentFile(null);
      setDetailRevision((revision) => revision + 1);
      setNotice("Attachment added to the request.");
    } catch (requestFailure) {
      setError(requestError(requestFailure, "The attachment could not be added."));
    } finally {
      setUploadingAttachment(false);
    }
  }

  async function openAttachment(ticketId: string, attachment: SupportAttachment) {
    if (!accessToken || !workspaceId) return;
    try {
      const file = await downloadSupportAttachment(ticketId, attachment.id, workspaceId, accessToken);
      const url = URL.createObjectURL(file);
      const link = document.createElement("a");
      link.href = url;
      link.download = attachment.file_name;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (requestFailure) {
      setError(requestError(requestFailure, "The attachment could not be downloaded."));
    }
  }

  const selectedWorkspace = workspaces.find((item) => item.id === workspaceId);

  return <div className="page-stack support-page" aria-busy={workspaceLoading || ticketLoading}>
    <section className="page-heading-row">
      <div><p className="section-label">Workspace help</p><h1>Support</h1><p>Open a request and keep the conversation with your team.</p><div className="support-help-links"><strong>Looking for a quick answer?</strong><Link href="/product">Explore how Sturdy works</Link><Link href="/security">Read about security and data handling</Link></div></div>
      {workspaces.length > 1 && <label className="support-workspace-select">Workspace<select aria-label="Support workspace" value={workspaceId} onChange={(event) => {
        setWorkspaceId(event.target.value);
        setTickets([]);
        setTicketDetail(null);
        setSelectedTicketId("");
        setNewAttachmentFile(null);
        setThreadAttachmentFile(null);
        setTicketLoading(true);
      }}>{workspaces.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}</select></label>}
    </section>

    {error && <div className="support-alert" role="alert">{error}</div>}
    {notice && <div className="support-notice" role="status">{notice}</div>}

    <div className="support-layout">
      <section className="support-ticket-column" aria-label="Support requests">
        <div className="support-column-heading"><div><h2>Your requests</h2><p>{selectedWorkspace?.name ?? "Workspace"}</p></div><span className="support-count">{tickets.length}</span></div>
        {ticketLoading && <p className="support-muted">Loading requests…</p>}
        {!ticketLoading && !tickets.length && <div className="support-empty"><span aria-hidden="true">◇</span><strong>No requests yet</strong><p>Send a note and your team can follow up here.</p></div>}
        <div className="support-ticket-list">
          {tickets.map((ticket) => <button className={`support-ticket-item ${ticket.id === selectedTicketId ? "is-selected" : ""}`} type="button" key={ticket.id} onClick={() => { setSelectedTicketId(ticket.id); setThreadAttachmentFile(null); }}>
            <span className={`support-ticket-status status-${ticket.status}`}>{ticket.status}</span>
            {ticket.priority === "high" && <span className="support-ticket-priority">Priority</span>}
            <strong>{ticket.subject}</strong>
            <span className="support-ticket-meta">{ticket.category} · {displayDate(ticket.last_message_at)}</span>
          </button>)}
        </div>
      </section>

      <section className="support-thread-column" aria-label="Support conversation">
        {!selectedTicketId && <div className="support-thread-empty"><strong>Choose a request</strong><p>Your messages and replies will appear in the conversation.</p></div>}
        {detailLoading && <p className="support-muted">Loading conversation…</p>}
        {currentTicketDetail && <>
          <div className="support-thread-heading">
            <div><span className={`support-ticket-status status-${currentTicketDetail.ticket.status}`}>{currentTicketDetail.ticket.status}</span>{currentTicketDetail.ticket.priority === "high" && <span className="support-ticket-priority">Priority support</span>}<h2>{currentTicketDetail.ticket.subject}</h2><p>{currentTicketDetail.ticket.category} · Opened {displayDate(currentTicketDetail.ticket.created_at)}</p></div>
            {canManage && <button className="button button-secondary button-compact" type="button" onClick={() => void changeStatus(currentTicketDetail.ticket.status === "closed" ? "open" : "closed")}>{currentTicketDetail.ticket.status === "closed" ? "Reopen" : "Close ticket"}</button>}
          </div>
          <div className="support-message-list">
            {currentTicketDetail.messages.map((message) => <article className={`support-message ${message.author_type === "staff" ? "is-staff" : ""} ${message.is_internal ? "is-internal" : ""}`} key={message.id}>
              <header><strong>{message.is_internal ? "Internal note" : message.author_type === "staff" ? "Support team" : "Workspace member"}</strong><time>{displayDate(message.created_at)}</time></header>
              <p>{message.body}</p>
              {message.delivery_status === "pending" && <small>Email updates are not available yet.</small>}
              {message.delivery_status === "failed" && <small>Email delivery failed; this message is still available in the ticket.</small>}
              {message.delivery_status === "sent" && <small>Email sent to the customer.</small>}
            </article>)}
          </div>
          {currentTicketDetail.attachments?.length > 0 && <div className="support-attachment-row" aria-label="Request attachments">{currentTicketDetail.attachments.map((attachment) => <button type="button" key={attachment.id} onClick={() => void openAttachment(selectedTicketId, attachment)}>{attachment.file_name} · {(attachment.file_size / 1024).toFixed(0)} KB</button>)}</div>}
          {threadAttachmentFile && <div className="support-attachment-row"><span>{threadAttachmentFile.name}</span><button type="button" disabled={uploadingAttachment} onClick={() => void attachFile(selectedTicketId, threadAttachmentFile)}>{uploadingAttachment ? "Adding…" : "Add attachment"}</button><button type="button" disabled={uploadingAttachment} onClick={() => setThreadAttachmentFile(null)}>Remove</button></div>}

          {canManage && <section className="support-ai-panel" aria-label="AI ticket assistance">
            <div className="support-ai-heading"><div><strong>AI-assisted drafting</strong><p>Drafts are private to admins and are never sent automatically.</p></div><button className="button button-secondary button-compact" type="button" disabled={!aiAvailable || generatingDraft} onClick={() => void generateAIDraft()}>{generatingDraft ? "Drafting…" : currentTicketDetail.ai_draft ? "Refresh draft" : "Summarize and draft"}</button></div>
            {!aiAvailable && <p className="support-muted">This feature isn’t available yet. Check back soon.</p>}
            {currentTicketDetail.ai_draft && <>
              <div className="support-ai-summary"><span>Summary</span><p>{currentTicketDetail.ai_draft.summary}</p></div>
              <div className="support-ai-draft"><div><span>Reply draft</span><span className={`ai-review-status ai-${currentTicketDetail.ai_draft.status}`}>{currentTicketDetail.ai_draft.status.replaceAll("_", " ")}</span></div><p>{currentTicketDetail.ai_draft.reply_draft}</p>
                {currentTicketDetail.ai_draft.status === "pending_review" && <div className="support-ai-review-actions"><button type="button" onClick={() => void reviewAIDraft("approved")}>Approve for editing</button><button type="button" onClick={() => void reviewAIDraft("rejected")}>Reject draft</button></div>}
              </div>
            </>}
          </section>}

          {currentTicketDetail.ticket.status !== "closed" && canCreate && <form className="support-reply-form" onSubmit={sendMessage}>
            <label htmlFor="support-reply">{canManage ? "Reply to the customer" : "Add a message"}</label>
            <textarea id="support-reply" aria-label="Reply message" value={replyText} onChange={(event) => setReplyText(event.target.value)} maxLength={10000} rows={4} placeholder="Write a clear reply or add details to the request." required />
            {canManage && <label className="support-internal-toggle"><input type="checkbox" checked={internalNote} onChange={(event) => setInternalNote(event.target.checked)} /> Add as an internal note only</label>}
              {canManage && !internalNote && !emailDeliveryConfigured && <p className="support-muted">Replies are saved to the ticket. Email updates aren’t available yet.</p>}
            <button className="button button-primary button-compact" type="submit" disabled={sending || !replyText.trim()}>{sending ? "Sending…" : internalNote ? "Add internal note" : canManage ? "Send reply" : "Send message"}</button>
          </form>}
          {currentTicketDetail.ticket.status === "closed" && <p className="support-muted">This request is closed. An owner or admin can reopen it if more help is needed.</p>}
        </>}
      </section>

      <aside className="support-intake-column">
        <div className="support-column-heading"><div><h2>New request</h2><p>Share enough detail to help your team investigate.</p></div></div>
        {!canCreate && <p className="support-muted">Viewer access is read-only. Ask a workspace admin to submit a support request.</p>}
        {canCreate && <form className="support-intake-form" onSubmit={submitTicket}>
          <label htmlFor="support-subject">Subject</label><input id="support-subject" value={subject} onChange={(event) => setSubject(event.target.value)} maxLength={160} placeholder="What do you need help with?" required />
          <label htmlFor="support-category">Category</label><select id="support-category" value={category} onChange={(event) => setCategory(event.target.value)}><option value="general">General question</option><option value="billing">Billing</option><option value="bug">Bug or unexpected result</option><option value="security">Security concern</option></select>
          <label htmlFor="support-message">Details</label><textarea id="support-message" value={newTicketMessage} onChange={(event) => setNewTicketMessage(event.target.value)} maxLength={10000} rows={5} placeholder="What happened, and what did you expect?" required />
          <label className="support-attachment-field" htmlFor="support-attachment">Optional attachment<input id="support-attachment" type="file" accept=".pdf,.png,.jpg,.jpeg,.csv,.txt,application/pdf,image/png,image/jpeg,text/csv,text/plain" onChange={(event) => {
            const selectedFile = event.target.files?.[0] ?? null;
            if (selectedFile && selectedFile.size > 5 * 1024 * 1024) {
              setError("Choose an attachment smaller than 5 MB.");
              event.target.value = "";
              setNewAttachmentFile(null);
              return;
            }
            const allowedTypes = new Set(["application/pdf", "image/png", "image/jpeg", "text/csv", "text/plain"]);
            const allowedExtensions = /\.(pdf|png|jpe?g|csv|txt)$/i;
            if (selectedFile && ((selectedFile.type && !allowedTypes.has(selectedFile.type)) || !allowedExtensions.test(selectedFile.name))) {
              setError("Choose a PDF, PNG, JPEG, CSV, or text file.");
              event.target.value = "";
              setNewAttachmentFile(null);
              return;
            }
            setError("");
            setNewAttachmentFile(selectedFile);
          }} /><small>PDF, PNG, JPEG, CSV, or text file up to 5 MB. Do not attach passwords, keys, or sensitive personal data.</small></label>
          <button className="button button-primary button-compact" type="submit" disabled={creating || !subject.trim() || !newTicketMessage.trim()}>{creating ? "Creating…" : "Create support request"}</button>
        </form>}
        <p className="support-privacy-note">Workspace members can create requests. Staff may use AI-assisted tools to prepare a summary or reply draft. Avoid passwords, API keys, payment details, and sensitive information. <Link href="/ai-usage">Read the AI use notice.</Link></p>
      </aside>
    </div>
  </div>;
}