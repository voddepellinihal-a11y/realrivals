export interface LeaderboardEntry {
  rank: number;
  user_id: string;
  username: string;
  display_name?: string | null;
  level: number;
  xp: number;
  streak: number;
}

interface LeaderboardCardProps {
  entries: LeaderboardEntry[];
  currentUserId?: string | null;
  loading?: boolean;
  live?: boolean;
}

export default function LeaderboardCard({
  entries,
  currentUserId,
  loading,
  live,
}: LeaderboardCardProps) {
  return (
    <div className="rounded-2xl border border-brand-edge bg-brand-surface p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2 className="text-xl font-medium text-white">Leaderboard</h2>
        <div className="flex items-center gap-2">
          {live && (
            <span className="flex items-center gap-1.5 text-xs font-medium text-emerald-300">
              <span className="h-2 w-2 rounded-full bg-emerald-400" aria-hidden="true" />
              Live
            </span>
          )}
          <p className="text-xs text-slate-400">
            Ranked by lifetime XP
          </p>
        </div>
      </div>

      {loading ? (
        <div role="status" aria-busy="true" aria-label="Loading standings" className="mt-4 space-y-3">
          {Array.from({ length: 5 }).map((_, i) => (
            <div key={i} className="flex items-center gap-3" aria-hidden="true">
              <div className="h-4 w-6 rounded bg-brand-edge motion-safe:animate-pulse" />
              <div className="h-4 flex-1 rounded bg-brand-edge motion-safe:animate-pulse" />
              <div className="h-4 w-20 rounded bg-brand-edge motion-safe:animate-pulse" />
            </div>
          ))}
          <span className="sr-only">Loading standings…</span>
        </div>
      ) : entries.length === 0 ? (
        <div role="status" className="mt-4 py-8 text-center">
          <h3 className="text-sm font-medium text-white">No ranked players yet</h3>
          <p className="mt-1 text-sm text-slate-400">
            Finish a routine to claim the top spot
          </p>
        </div>
      ) : (
        <ol
          className="mt-4 border-t border-brand-edge"
          aria-live="polite"
          aria-label="Live leaderboard standings"
        >
          {entries.map((entry) => {
            const isMe = entry.user_id === currentUserId;
            return (
              <li
                key={entry.user_id}
                className={`flex items-center gap-3 border-b border-brand-edge py-3 last:border-b-0 ${
                  isMe ? "bg-brand-accent/5" : ""
                }`}
              >
                <span
                  className={`w-6 shrink-0 text-center text-sm tabular-nums ${
                    entry.rank === 1 ? "text-brand-accent" : "text-slate-500"
                  }`}
                >
                  {entry.rank}
                </span>
                <span
                  className={`min-w-0 flex-1 truncate text-sm ${
                    isMe ? "font-semibold text-white" : "font-medium text-slate-200"
                  }`}
                >
                  {entry.username}
                  {isMe && <span className="ml-2 text-xs text-slate-400">you</span>}
                </span>
                {entry.streak > 0 && (
                  <span className="shrink-0 text-xs tabular-nums text-slate-400">
                    {entry.streak}d
                  </span>
                )}
                <span className="shrink-0 text-xs tabular-nums text-slate-400">
                  Lv {entry.level}
                </span>
                <span className="w-20 shrink-0 text-right text-sm font-medium tabular-nums text-brand-accent">
                  {entry.xp.toLocaleString()} XP
                </span>
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}
