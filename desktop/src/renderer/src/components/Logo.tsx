export function Logo({ size = 22 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" strokeWidth="4.4" aria-hidden="true">
      <path d="M5 3v9.5a7 7 0 0 0 6 6.93" stroke="var(--device)" />
      <path d="M19 3v9.5a7 7 0 0 1-6 6.93" stroke="var(--cloud)" />
    </svg>
  )
}
