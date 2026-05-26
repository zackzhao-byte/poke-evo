import type { ReactNode } from 'react'

interface Props {
  children: ReactNode
  className?: string
  level?: 'h1' | 'h2' | 'h3'
}

export function PixelLabel({ children, className = '', level = 'h2' }: Props) {
  const Tag = level
  const sizeClass = level === 'h1' ? 'text-sm' : level === 'h2' ? 'text-xs' : 'text-[10px]'
  return (
    <Tag className={`font-pixel tracking-wider ${sizeClass} ${className}`}>
      {children}
    </Tag>
  )
}
