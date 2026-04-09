import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';

export interface TokenUsage {
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
}

export interface SessionListItem {
  session_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface SessionMessageItem {
  user_message: string;
  assistant_answer: string;
  category: 'general' | 'data';
  query_run: string | null;
  query_result_count: number;
  token_usage: TokenUsage;
  created_at: string;
}

export interface SessionMessagesResponse {
  session_id: string;
  session_title: string;
  total_messages: number;
  messages: SessionMessageItem[];
}

export interface ChatSendResponse {
  status_code: number;
  success: boolean;
  result_state: 'general_response' | 'data_found' | 'no_data';
  session_id: string;
  session_title: string;
  category: 'general' | 'data';
  query_run: string | null;
  query_result_count: number;
  answer: string;
  token_usage_message: TokenUsage;
  token_usage_session_total: TokenUsage;
  created_at: string;
}

@Injectable({ providedIn: 'root' })
export class ChatApiService {
  private readonly apiBase = this.resolveApiBase();

  constructor(private readonly http: HttpClient) {}

  listSessions(): Observable<SessionListItem[]> {
    return this.http.get<SessionListItem[]>(`${this.apiBase}/session/list`);
  }

  getSessionMessages(sessionId: string): Observable<SessionMessagesResponse> {
    return this.http.get<SessionMessagesResponse>(`${this.apiBase}/session/${encodeURIComponent(sessionId)}/messages`);
  }

  sendMessage(sessionId: string | null, message: string): Observable<ChatSendResponse> {
    return this.http.post<ChatSendResponse>(`${this.apiBase}/chat/send`, {
      session_id: sessionId,
      message,
    });
  }

  private resolveApiBase(): string {
    if (typeof window === 'undefined') {
      return 'http://127.0.0.1:8000/ews-chainiq-procurement';
    }

    const protocol = window.location.protocol;
    const host = window.location.hostname || '127.0.0.1';
    return `${protocol}//${host}:8000/ews-chainiq-procurement`;
  }
}
