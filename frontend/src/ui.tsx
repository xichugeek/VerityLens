import { createContext, useContext, useEffect, useRef, type ReactNode, type ComponentProps } from 'react'
import { X, CornerUpLeft } from 'lucide-react'
import { type Seek, timecode } from './api'

export type T = (zh: string, en: string) => string
export const Language = createContext(false)
export function useT(): T {
  const en = useContext(Language)
  return en ? english : chinese
}
const chinese: T = (s) => s
const english: T = (_, s) => s
export function IconButton({ label, children, ...rest }: ComponentProps<'button'> & { label: string }) {
  return (
    <button type="button" className="icon" title={label} aria-label={label} {...rest}>
      {children}
    </button>
  )
}
export function Modal({
  title,
  onClose,
  children,
  locked = false,
}: {
  title: string
  onClose: () => void
  children: ReactNode
  locked?: boolean
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const t = useT()
  useEffect(() => {
    const el = dialog.current!
    el.showModal()
    return () => el.close()
  }, [])
  return (
    <dialog
      ref={dialog}
      onCancel={(e) => {
        e.preventDefault()
        if (!locked) onClose()
      }}
      aria-label={title}
    >
      <div className="dialog-head">
        <h2>{title}</h2>
        <IconButton disabled={locked} label={t('关闭', 'Close')} onClick={onClose}>
          <X />
        </IconButton>
      </div>
      {children}
    </dialog>
  )
}
export function Stamp({ at, id, seek }: { at: number; id?: string; seek: Seek }) {
  const t = useT()
  return (
    <button
      className="stamp"
      data-testid="seek-result"
      onClick={() => seek(at, id)}
      title={t('跳到视频', 'Jump to video')}
    >
      <CornerUpLeft size={12} />
      {timecode(at, 1)}
    </button>
  )
}
export const defaultProject = 'VerityLens'
export const label = (pair: string[], t: T) => t(pair[0], pair[1])
export function Empty({
  icon,
  title,
  body,
  action,
}: {
  icon: ReactNode
  title: string
  body?: string
  action?: ReactNode
}) {
  return (
    <div className="empty">
      <span>{icon}</span>
      <b>{title}</b>
      {body && <p>{body}</p>}
      {action}
    </div>
  )
}
