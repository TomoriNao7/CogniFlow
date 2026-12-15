/* ============================================================================
   AvatarPulse · AI 头像脉冲
   客服回答中"思考中"的环形脉冲指示，配合三点跳动。
   ========================================================================== */
import { motion } from 'framer-motion';
import { Bot } from 'lucide-react';

export interface AvatarPulseProps {
  size?: number;
  /** 是否处于思考态（显示脉冲环） */
  thinking?: boolean;
  className?: string;
}

export function AvatarPulse({ size = 32, thinking = false, className = '' }: AvatarPulseProps) {
  return (
    <div className={`relative inline-flex items-center justify-center ${className}`} style={{ width: size, height: size }}>
      <div
        className="rounded-full bg-ai-weak flex items-center justify-center text-ai"
        style={{ width: size, height: size }}
      >
        <Bot className="w-1/2 h-1/2" />
      </div>
      {thinking && (
        <>
          <motion.span
            className="absolute inset-0 rounded-full border-2 border-ai"
            animate={{ scale: 1.4, opacity: [0.6, 0] }}
            transition={{ duration: 1.4, repeat: Infinity, ease: 'easeOut' }}
          />
          <motion.span
            className="absolute inset-0 rounded-full border-2 border-ai"
            animate={{ scale: 1.4, opacity: [0.6, 0] }}
            transition={{ duration: 1.4, repeat: Infinity, ease: 'easeOut', delay: 0.5 }}
          />
        </>
      )}
    </div>
  );
}
