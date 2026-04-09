const fs = require('fs');
let code = fs.readFileSync('app.ts', 'utf8');

// Add blocks to UiMessage
code = code.replace(
  /type UiMessage = \{[\s\S]*?pending\?: boolean;\n\};/,
  `type UiMessage = {
  role: 'user' | 'assistant';
  text: string;
  timestamp: string;
  queryRun?: string | null;
  queryResultCount?: number;
  pending?: boolean;
  blocks?: ContentBlock[];
};`
);

// fix toUiMessages
code = code.replace(
  /text: item.user_message,\n\s*timestamp: item.created_at,/,
  `text: item.user_message,
        timestamp: item.created_at,
        blocks: this.renderBlocks(item.user_message),`
);
code = code.replace(
  /text: item.assistant_answer,\n\s*timestamp: item.created_at,\n\s*queryRun: item.query_run,\n\s*queryResultCount: item.query_result_count,/,
  `text: item.assistant_answer,
        timestamp: item.created_at,
        queryRun: item.query_run,
        queryResultCount: item.query_result_count,
        blocks: this.renderBlocks(this.cleanMessageText(item.assistant_answer)),`
);

// fix onSendSuccess
code = code.replace(
  /text: response.answer,\n\s*timestamp: response.created_at,\n\s*queryRun: response.query_run,\n\s*queryResultCount: response.query_result_count,/,
  `text: response.answer,
        timestamp: response.created_at,
        queryRun: response.query_run,
        queryResultCount: response.query_result_count,
        blocks: this.renderBlocks(this.cleanMessageText(response.answer)),`
);

// fix sendMessage adding pending message
code = code.replace(
  /role: 'user',\n\s*text: message,\n\s*timestamp: now,/,
  `role: 'user',
        text: message,
        timestamp: now,
        blocks: this.renderBlocks(message),`
);
code = code.replace(
  /role: 'assistant',\n\s*text: '',\n\s*timestamp: now,\n\s*pending: true,/,
  `role: 'assistant',
        text: '',
        timestamp: now,
        pending: true,
        blocks: [],`
);

// fix error fallback in sendMessage
code = code.replace(
  /role: 'assistant',\n\s*text: 'I could not process that request. Please try again.',\n\s*timestamp: new Date\(\).toISOString\(\),/,
  `role: 'assistant',
              text: 'I could not process that request. Please try again.',
              timestamp: new Date().toISOString(),
              blocks: [{ type: 'text', content: 'I could not process that request. Please try again.' }],`
);

// add cleanMessageText to the class
const classMethodStr = `
  private cleanMessageText(text: string): string {
    if (!text) return '';
    return text.replace(/\`\`\`(?:sql)?(?:\\n|[\\s\\S])*?\`\`\`/gi, '').trim();
  }

  private parseMarkdownInline(text: string): string {
    if (!text) return '';
    let html = text.replace(/\\*\\*([\\s\\S]*?)\\*\\*/g, '<strong>$1</strong>');
    html = html.replace(/\\*([\\s\\S]*?)\\*/g, '<em>$1</em>');
    html = html.replace(/\`([^\`]+)\`/g, '<code>$1</code>');
    return html;
  }
`;

code = code.replace(/  private parseMarkdownInline\([\s\S]*?return html;\n  \}/, classMethodStr.trim());

fs.writeFileSync('app.ts', code);
