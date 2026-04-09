import { CommonModule } from '@angular/common';
import { Component, ElementRef, OnDestroy, OnInit, ViewChild, ChangeDetectorRef } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { finalize } from 'rxjs';
import {
  ChatApiService,
  ChatSendResponse,
  SessionListItem,
  SessionMessageItem,
} from './core/chat-api.service';

type UiMessage = {
  role: 'user' | 'assistant';
  text: string;
  timestamp: string;
  queryRun?: string | null;
  queryResultCount?: number;
  pending?: boolean;
  blocks?: ContentBlock[];
};

type ContentBlock =
  | { type: 'text'; content: string }
  | { type: 'table'; headers: string[]; rows: string[][] };

@Component({
  selector: 'app-root',
  imports: [CommonModule, FormsModule],
  templateUrl: './app.html',
  styleUrl: './app.scss'
})
export class App implements OnInit {
  @ViewChild('messagesContainer') messagesContainer?: ElementRef<HTMLElement>;
  sessions: SessionListItem[] = [];
  readonly visibleSessionLimit = 5;
  showAllSessions = false;
  selectedSessionId: string | null = null;
  selectedSessionTitle = 'New conversation';
  messages: UiMessage[] = [];
  messageText = '';
  loadingSessions = false;
  loadingMessages = false;
  showSessionLoadingIndicator = false;
  sessionLoadError = '';
  sendingMessage = false;
  sidebarOpen = true;
  private sessionsRefreshHandle: ReturnType<typeof setInterval> | null = null;
  private sessionLoadingIndicatorHandle: ReturnType<typeof setTimeout> | null = null;
  private sessionRetryHandle: ReturnType<typeof setTimeout> | null = null;
  private sessionRetryCount = 0;

  constructor(private readonly api: ChatApiService, private readonly cdr: ChangeDetectorRef) {}

  ngOnInit(): void {
    this.startNewConversation();
    this.fetchSessions();
    this.sessionsRefreshHandle = setInterval(() => this.fetchSessions(true), 20000);
  }

  ngOnDestroy(): void {
    if (this.sessionsRefreshHandle) {
      clearInterval(this.sessionsRefreshHandle);
    }
    if (this.sessionLoadingIndicatorHandle) {
      clearTimeout(this.sessionLoadingIndicatorHandle);
    }
    if (this.sessionRetryHandle) {
      clearTimeout(this.sessionRetryHandle);
    }
  }

  fetchSessions(background = false): void {
    if (!background) {
      this.loadingSessions = true;
    }
    this.api
      .listSessions()
      .pipe(
        finalize(() => {
          if (!background) {
            this.loadingSessions = false;
          }
        }),
      )
      .subscribe({
        next: (sessions) => {
          this.sessions = sessions.map((session) => ({
            ...session,
            title: this.normalizeSessionTitle(session.title),
          }));
          this.sessionLoadError = '';
          this.sessionRetryCount = 0;
          if (this.sessionRetryHandle) {
            clearTimeout(this.sessionRetryHandle);
            this.sessionRetryHandle = null;
          }
        },
        error: () => {
          if (!background) {
            this.sessions = [];
            this.sessionLoadError = 'Could not load sessions.';
          }
          this.queueSessionRetry();
        },
      });
  }

  openSession(session: SessionListItem): void {
    if (this.selectedSessionId === session.session_id && this.messages.length > 0) {
      return;
    }

    this.selectedSessionId = session.session_id;
    this.selectedSessionTitle = this.normalizeSessionTitle(session.title);
    this.messages = [];
    this.loadingMessages = true;
    this.showSessionLoadingIndicator = false;
    if (this.sessionLoadingIndicatorHandle) {
      clearTimeout(this.sessionLoadingIndicatorHandle);
    }
    this.sessionLoadingIndicatorHandle = setTimeout(() => {
      if (this.loadingMessages) {
        this.showSessionLoadingIndicator = true;
      }
    }, 350);
    this.sessionLoadError = '';
    
    if (window.innerWidth <= 768) {
      this.sidebarOpen = false;
    }

    this.cdr.detectChanges();

    this.api
      .getSessionMessages(session.session_id)
      .pipe(
        finalize(() => {
          this.loadingMessages = false;
          this.showSessionLoadingIndicator = false;
          if (this.sessionLoadingIndicatorHandle) {
            clearTimeout(this.sessionLoadingIndicatorHandle);
            this.sessionLoadingIndicatorHandle = null;
          }
          this.cdr.detectChanges();
        }),
      )
      .subscribe({
        next: (payload) => {
          this.messages = this.toUiMessages(payload.messages);
          this.selectedSessionTitle = this.normalizeSessionTitle(payload.session_title || session.title);
          this.scheduleScrollToBottom();
          this.cdr.detectChanges();
        },
        error: () => {
          this.messages = [];
          this.sessionLoadError = 'Could not load this session. Please try again.';
          this.cdr.detectChanges();
        },
      });
  }

  startNewConversation(): void {
    this.selectedSessionId = null;
    this.selectedSessionTitle = 'New conversation';
    this.messages = [];
    this.messageText = '';
  }

  sendMessage(): void {
    const message = this.messageText.trim();
    if (!message || this.sendingMessage) {
      return;
    }

    const now = new Date().toISOString();
    this.messages = [
      ...this.messages,
      {
        role: 'user',
        text: message,
        timestamp: now,
        blocks: this.renderBlocks(message),
      },
      {
        role: 'assistant',
        text: '',
        timestamp: now,
        pending: true,
        blocks: [],
      },
    ];
    this.scheduleScrollToBottom();
    this.messageText = '';
    this.sendingMessage = true;

    const currentSessionId = this.selectedSessionId;

    this.api
      .sendMessage(currentSessionId, message)
      .pipe(finalize(() => {
        this.sendingMessage = false;
        this.cdr.detectChanges();
      }))
      .subscribe({
        next: (response) => {
          if (this.selectedSessionId !== response.session_id && currentSessionId !== null && this.selectedSessionId !== currentSessionId) {
             this.fetchSessions();
             return;
          }
          this.onSendSuccess(response);
          this.cdr.detectChanges();
        },
        error: () => {
          if (this.selectedSessionId !== currentSessionId) {
             return;
          }
          const withoutPending = this.messages.filter((item) => !item.pending);
          this.messages = [
            ...withoutPending,
            {
              role: 'assistant',
              text: 'I could not process that request. Please try again.',
              timestamp: new Date().toISOString(),
              blocks: [{ type: 'text', content: 'I could not process that request. Please try again.' }],
            },
          ];
          this.scheduleScrollToBottom();
          this.cdr.detectChanges();
        },
      });
  }

  get displayedSessions(): SessionListItem[] {
    if (this.showAllSessions) {
      return this.sessions;
    }
    return this.sessions.slice(0, this.visibleSessionLimit);
  }

  get hasMoreSessions(): boolean {
    return this.sessions.length > this.visibleSessionLimit;
  }

  toggleShowAllSessions(): void {
    this.showAllSessions = !this.showAllSessions;
  }

  onComposerInput(element: HTMLTextAreaElement): void {
    element.style.height = '0px';
    const next = Math.min(element.scrollHeight, 220);
    element.style.height = `${Math.max(next, 52)}px`;
  }

  trackSession(_: number, item: SessionListItem): string {
    return item.session_id;
  }

  trackMessage(index: number): number {
    return index;
  }

  formatTime(value: string): string {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) {
      return '';
    }
    return new Intl.DateTimeFormat(undefined, {
      hour: '2-digit',
      minute: '2-digit',
    }).format(date);
  }

private cleanMessageText(text: string): string {
    if (!text) return '';
    return text.replace(/```(?:sql)?(?:\n|[\s\S])*?```/gi, '').trim();
  }


  private parseMarkdownInline(text: string): string {
    if (!text) return '';
    let html = text.replace(/\*\*([\s\S]*?)\*\*/g, '<strong>$1</strong>');
    html = html.replace(/\*([\s\S]*?)\*/g, '<em>$1</em>');
    html = html.replace(/`([^`]+)`/g, '<code>$1</code>');
    return html;
  }

  renderBlocks(text: string): ContentBlock[] {
    if (!text) {
      return [{ type: 'text', content: '' }];
    }

    const normalizedText = this.normalizeInlineTableText(text);

    const tablePattern = /(\|[^\n]*\|\s*\n\|[\s:\-|]+\|\s*\n(?:\|[^\n]*\|\s*\n?)*)/g;
    const blocks: ContentBlock[] = [];
    let cursor = 0;
    let match = tablePattern.exec(normalizedText);

    while (match) {
      const index = match.index;
      const tableText = match[0];

      if (index > cursor) {
        const before = normalizedText.slice(cursor, index).trim();
        if (before) {
          blocks.push({ type: 'text', content: this.parseMarkdownInline(before) });
        }
      }

      const parsed = this.parseMarkdownTable(tableText);
      if (parsed) {
        blocks.push({ type: 'table', headers: parsed.headers.map(h => this.parseMarkdownInline(h)), rows: parsed.rows.map(row => row.map(cell => this.parseMarkdownInline(cell))) });
      } else {
        blocks.push({ type: 'text', content: this.parseMarkdownInline(tableText) });
      }

      cursor = index + tableText.length;
      match = tablePattern.exec(normalizedText);
    }

    if (cursor < normalizedText.length) {
      const after = normalizedText.slice(cursor).trim();
      if (after) {
        blocks.push({ type: 'text', content: this.parseMarkdownInline(after) });
      }
    }

    if (blocks.length === 0) {
      blocks.push({ type: 'text', content: this.parseMarkdownInline(normalizedText) });
    }
    return blocks;
  }

  private parseMarkdownTable(raw: string): { headers: string[]; rows: string[][] } | null {
    const lines = raw
      .split('\n')
      .map((line) => line.trim())
      .filter((line) => line.length > 0);

    if (lines.length < 3) {
      return null;
    }

    const toCells = (line: string): string[] =>
      line
        .replace(/^\|/, '')
        .replace(/\|$/, '')
        .split('|')
        .map((cell) => cell.trim());

    const headers = toCells(lines[0]);
    const rows = lines.slice(2).map(toCells);
    return { headers, rows };
  }

  private onSendSuccess(response: ChatSendResponse): void {
    this.selectedSessionId = response.session_id;
    this.selectedSessionTitle = this.normalizeSessionTitle(response.session_title);
    const withoutPending = this.messages.filter((item) => !item.pending);
    this.messages = [
      ...withoutPending,
      {
        role: 'assistant',
        text: response.answer,
        timestamp: response.created_at,
        queryRun: response.query_run,
        queryResultCount: response.query_result_count,
        blocks: this.renderBlocks(this.cleanMessageText(response.answer)),
      },
    ];
    this.scheduleScrollToBottom();
    this.fetchSessions();
  }

  private toUiMessages(serverMessages: SessionMessageItem[]): UiMessage[] {
    const mapped: UiMessage[] = [];
    serverMessages.forEach((item) => {
      mapped.push({
        role: 'user',
        text: item.user_message,
        timestamp: item.created_at,
        blocks: this.renderBlocks(item.user_message),
      });
      mapped.push({
        role: 'assistant',
        text: item.assistant_answer,
        timestamp: item.created_at,
        queryRun: item.query_run,
        queryResultCount: item.query_result_count,
        blocks: this.renderBlocks(this.cleanMessageText(item.assistant_answer)),
      });
    });
    return mapped;
  }

  private normalizeSessionTitle(rawTitle: string): string {
    const title = (rawTitle || '').trim();
    if (!title) {
      return 'New conversation';
    }
    return title.replace(/^["'“”‘’\s]+|["'“”‘’\s]+$/g, '');
  }

  private normalizeInlineTableText(text: string): string {
    if (!text.includes('|') || text.includes('\n|')) {
      return text;
    }

    if (text.includes('|---') || text.includes('| ---')) {
      const firstPipe = text.indexOf('|');
      if (firstPipe < 0) {
        return text;
      }
      const leadText = text.slice(0, firstPipe).trimEnd();
      const tableText = text.slice(firstPipe).replace(/\|\s+\|/g, '|\n|');
      return `${leadText}\n${tableText}`.trim();
    }

    return text;
  }

  private scheduleScrollToBottom(): void {
    setTimeout(() => {
      const element = this.messagesContainer?.nativeElement;
      if (!element) {
        return;
      }
      element.scrollTop = element.scrollHeight;
    }, 0);
  }

  private queueSessionRetry(): void {
    if (this.sessionRetryCount >= 3 || this.sessionRetryHandle) {
      return;
    }
    this.sessionRetryCount += 1;
    this.sessionRetryHandle = setTimeout(() => {
      this.sessionRetryHandle = null;
      this.fetchSessions(true);
    }, 1200 * this.sessionRetryCount);
  }
}
