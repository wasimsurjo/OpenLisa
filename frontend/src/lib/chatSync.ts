// Keeps chats on the host as well as in this browser, so every device sees the
// same history. Failures are ignored: the browser copy stays the working one.

import type { Conversation } from '../types';
import { apiFetch } from './api';

const PUSH_DELAY_MS = 1500;

// Last `updatedAt` the host is known to hold for each chat.
const onHost = new Map<string, number>();
let pending: Record<string, Conversation> | null = null;
let timer: ReturnType<typeof setTimeout> | undefined;

export interface RemoteChats {
  conversations: Conversation[];
  deleted: string[];
}

export async function fetchRemoteChats(): Promise<RemoteChats | null> {
  try {
    const res = await apiFetch('/v1/chat-history');
    if (!res.ok) return null;
    const data = await res.json();
    return {
      conversations: Array.isArray(data.conversations) ? data.conversations : [],
      deleted: Array.isArray(data.deleted) ? data.deleted : [],
    };
  } catch {
    return null;
  }
}

export function markOnHost(id: string, updatedAt: number): void {
  onHost.set(id, updatedAt);
}

async function pushChat(chat: Conversation): Promise<void> {
  // Audio links point at this browser's memory, so they mean nothing elsewhere.
  const messages = chat.messages.map(({ audio: _audio, ...rest }) => rest);
  try {
    const res = await apiFetch(`/v1/chat-history/${encodeURIComponent(chat.id)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...chat, messages }),
    });
    if (res.ok) onHost.set(chat.id, chat.updatedAt);
  } catch {
    // Offline or an older server; the next save tries again.
  }
}

/** Send changed chats to the host shortly after the last save. */
export function scheduleChatPush(chats: Record<string, Conversation>): void {
  pending = chats;
  clearTimeout(timer);
  timer = setTimeout(() => {
    const batch = pending;
    pending = null;
    if (!batch) return;
    for (const chat of Object.values(batch)) {
      if (chat.messages.length > 0 && onHost.get(chat.id) !== chat.updatedAt) {
        void pushChat(chat);
      }
    }
  }, PUSH_DELAY_MS);
}

export async function deleteRemoteChat(id: string): Promise<void> {
  onHost.delete(id);
  try {
    await apiFetch(`/v1/chat-history/${encodeURIComponent(id)}`, { method: 'DELETE' });
  } catch {
    // The chat is gone locally; it may reappear here until the host is reachable.
  }
}
