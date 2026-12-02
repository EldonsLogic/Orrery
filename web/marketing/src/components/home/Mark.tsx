/** The Seshna mark, light or dark variant by the page theme (CSS swap, same as the header lockup). Decorative. */
export function Mark({ size, className = '' }: { size: number; className?: string }) {
  return (
    <>
      <img className={`h-mark-light ${className}`} src="/brand/mark-primary.svg" alt="" width={size} height={size} />
      <img className={`h-mark-dark ${className}`} src="/brand/mark-dark.svg" alt="" width={size} height={size} />
    </>
  );
}
