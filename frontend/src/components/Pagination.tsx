interface PaginationProps {
  previous?: () => void;
  next?: () => void;
  loading: boolean;
  label: string;
}

export function Pagination({ previous, next, loading, label }: PaginationProps) {
  if (!previous && !next) return null;
  const buttonStyle = 'min-h-9 px-3 rounded-lg border border-slate-200 bg-white text-xs font-bold text-slate-700 hover:bg-slate-50 disabled:opacity-50';
  return (
    <nav aria-label={label} className="flex items-center justify-end gap-2">
      <button type="button" className={buttonStyle} onClick={previous} disabled={loading || !previous}>Previous</button>
      <button type="button" className={buttonStyle} onClick={next} disabled={loading || !next}>Next</button>
    </nav>
  );
}
