/* ============================================================================
   Typewriter · 打字机文本
   逐字显现，适合客服回答的"生成中"表现。
   ========================================================================== */
import { useEffect, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';

export interface TypewriterProps {
  text: string;
  /** 打字速度（毫秒/字） */
  speed?: number;
  /** 完成后是否保留（false 则清空重置） */
  keep?: boolean;
  className?: string;
  onDone?: () => void;
}

export function Typewriter({ text, speed = 16, keep = true, className = '', onDone }: TypewriterProps) {
  const [shown, setShown] = useState('');
  const [done, setDone] = useState(false);

  useEffect(() => {
    setShown('');
    setDone(false);
    if (!text) {
      setDone(true);
      onDone?.();
      return;
    }
    let i = 0;
    let timer: ReturnType<typeof setTimeout>;
    const tick = () => {
      i += 1;
      setShown(text.slice(0, i));
      if (i < text.length) {
        timer = setTimeout(tick, speed);
      } else {
        setDone(true);
        onDone?.();
      }
    };
    timer = setTimeout(tick, speed);
    return () => clearTimeout(timer);
  }, [text, speed, onDone]);

  return (
    <span className={className}>
      <AnimatePresence mode="wait">
        {keep && !done ? <motion.span key="p" initial={{ opacity: 1 }} exit={{ opacity: 1 }}>{shown}</motion.span> : <motion.span key="f" initial={{ opacity: 1 }}>{shown}</motion.span>}
      </AnimatePresence>
    </span>
  );
}
