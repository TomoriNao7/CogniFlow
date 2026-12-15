/* ============================================================================
   ChatInput · 聊天输入框
   自适应高度 textarea，回车发送，支持发送按钮与流式中状态。
   ========================================================================== */
import { useEffect, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { SendHorizonal } from 'lucide-react';
import { Spinner } from '../ui/Spinner';

export interface ChatInputProps {
  onSend: (text: string) => void;
  disabled?: boolean;
  placeholder?: string;
}

export function ChatInput({ onSend, disabled, placeholder = '请输入您的问题…' }: ChatInputProps) {
  const [value, setValue] = useState('');
  const ref = useRef<HTMLTextAreaElement>(null);

  // 自适应高度
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 120)}px`;
  }, [value]);

  const submit = () => {
    const text = value.trim();
    if (!text || disabled) return;
    onSend(text);
    setValue('');
  };

  return (
    <div className="border-t border-line-soft bg-card/80 backdrop-blur p-3">
      <div className="flex items-end gap-2 bg-bg border border-line rounded-cg-sm px-3 py-2 focus-within:border-primary focus-within:shadow-cg-glow-primary transition-colors">
        <textarea
          ref={ref}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault();
              submit();
            }
          }}
          rows={1}
          placeholder={placeholder}
          disabled={disabled}
          className="flex-1 min-w-0 bg-transparent outline-none text-sm text-text placeholder:text-faint resize-none leading-relaxed max-h-[120px]"
        />
        <motion.button
          whileTap={{ scale: 0.92 }}
          onClick={submit}
          disabled={disabled || !value.trim()}
          className="shrink-0 w-8 h-8 rounded-cg-xs bg-primary text-white flex items-center justify-center disabled:opacity-40"
          aria-label="发送"
        >
          {disabled ? <Spinner size={15} /> : <SendHorizonal className="w-4 h-4" />}
        </motion.button>
      </div>
      <p className="text-[10px] text-faint mt-1.5 text-center">AI 回答由规则质检 + 知识库生成，重要业务以官方说明为准</p>
    </div>
  );
}
