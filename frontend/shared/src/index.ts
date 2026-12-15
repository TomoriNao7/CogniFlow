/* ============================================================================
   @cogniflow/shared 统一导出入口
   各 app 通过 `import { Button, useChatStore } from '@cogniflow/shared'` 引用。
   ========================================================================== */

// 说明：样式（tokens.css / global.css）由各 app 在入口处按路径直接引入，
// 这里不再做 default 重导出——CSS 文件没有 JS 导出，重导出会在 dev 下报错。

// API 与类型
export * from './api/types';
export * from './api/client';

// 会话内核（ChatMessage 与 api/types 重名，此处显式导出，避免歧义）
export {
  useChatStore,
  abortChat,
  submitFeedback,
  emptySession,
  selectSession,
  type ChatSession,
  type ChatMessage,
  type ChatStatus,
} from './chat/store';

// UI 基础组件
export { Button } from './components/ui/Button';
export type { ButtonProps, ButtonVariant, ButtonSize } from './components/ui/Button';
export { Card } from './components/ui/Card';
export type { CardProps } from './components/ui/Card';
export { Badge } from './components/ui/Badge';
export type { BadgeProps, BadgeTone } from './components/ui/Badge';
export { Input } from './components/ui/Input';
export type { InputProps } from './components/ui/Input';
export { Select } from './components/ui/Select';
export type { SelectProps, SelectOption } from './components/ui/Select';
export { Switch } from './components/ui/Switch';
export type { SwitchProps } from './components/ui/Switch';
export { Skeleton } from './components/ui/Skeleton';
export type { SkeletonProps } from './components/ui/Skeleton';
export { Modal } from './components/ui/Modal';
export type { ModalProps } from './components/ui/Modal';
export { Table } from './components/ui/Table';
export type { TableProps, TableColumn } from './components/ui/Table';
export { Empty } from './components/ui/Empty';
export type { EmptyProps } from './components/ui/Empty';
export { Spinner } from './components/ui/Spinner';
export type { SpinnerProps } from './components/ui/Spinner';
export { ToastContainer, toast } from './components/ui/Toast';
export type { ToastType } from './components/ui/Toast';

// 动效组件
export { FadeUp, SlideInRight, Stagger, StaggerItem, pageVariants, staggerItem } from './components/motion/Transitions';
export type { FadeUpProps, StaggerProps } from './components/motion/Transitions';
export { CountUp } from './components/motion/CountUp';
export type { CountUpProps } from './components/motion/CountUp';
export { Typewriter } from './components/motion/Typewriter';
export type { TypewriterProps } from './components/motion/Typewriter';
export { PageTransition } from './components/motion/PageTransition';
export type { PageTransitionProps } from './components/motion/PageTransition';
export { ProgressBar } from './components/motion/ProgressBar';
export type { ProgressBarProps } from './components/motion/ProgressBar';
export { AvatarPulse } from './components/motion/AvatarPulse';
export type { AvatarPulseProps } from './components/motion/AvatarPulse';

// 会话组件
export { ChatPanel } from './components/chat/ChatPanel';
export type { ChatPanelProps } from './components/chat/ChatPanel';
export { ChatWidget } from './components/chat/ChatWidget';
export type { ChatWidgetProps } from './components/chat/ChatWidget';
export { MessageList } from './components/chat/MessageList';
export type { MessageListProps } from './components/chat/MessageList';
export { ChatInput } from './components/chat/ChatInput';
export type { ChatInputProps } from './components/chat/ChatInput';
export { ChatBubble, TypingIndicator } from './components/chat/ChatBubble';
export type { ChatBubbleProps } from './components/chat/ChatBubble';
export { QuickReply } from './components/chat/QuickReply';
export type { QuickReplyProps } from './components/chat/QuickReply';
export { HandoffNotice, FeedbackButtons } from './components/chat/HandoffNotice';
export type { HandoffNoticeProps } from './components/chat/HandoffNotice';
