import { useState } from "react";

interface VersusChallenge {
  id: string;
  title: string;
  description: string;
  category: string;
  xp_reward: number;
  proof_type: string;
  status: string;
  is_challenger: boolean;
  opponent_id: string;
  opponent_username: string;
  created_at: string;
}

interface VersusCardProps {
  challenge: VersusChallenge;
  onAccept: (id: string) => void;
  onDecline: (id: string) => void;
  onViewProof: (challengeId: string) => void;
  onEdit?: (challenge: VersusChallenge) => void;
}

export default function VersusCard({
  challenge,
  onAccept,
  onDecline,
  onViewProof,
  onEdit,
}: VersusCardProps) {
  const [busy, setBusy] = useState(false);

  const isPending = challenge.status === "PENDING_ACCEPTANCE";
  const isChallenger = challenge.is_challenger;
  const isActive = challenge.status === "ACTIVE";

  const handleAccept = async () => {
    setBusy(true);
    onAccept?.(challenge.id);
    setBusy(false);
  };

  return (
    <div className="rounded-2xl border border-brand-edge bg-brand-surface p-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-lg border border-brand-edge bg-brand-base text-base font-medium text-slate-100">
            {challenge.opponent_username?.[0]?.toUpperCase() ?? "?"}
          </div>
          <div>
            <p className="text-xs text-slate-400">Rival vs you</p>
            <h3 className="font-medium text-white">{challenge.title}</h3>
          </div>
        </div>
        <div className="text-right">
          <span className="text-sm font-medium tabular-nums text-brand-accent">
            +{challenge.xp_reward} XP
          </span>
          <p className="mt-1 text-xs text-slate-500">{challenge.category}</p>
        </div>
      </div>

      {challenge.description && <p className="mt-3 text-sm text-slate-400">{challenge.description}</p>}

      <div className="mt-3 flex items-center gap-2 text-xs text-slate-500">
        <span>{challenge.proof_type} proof</span>
        <span>vs {challenge.opponent_username}</span>
      </div>

      <div className="mt-4 flex gap-2">
        {isPending && !isChallenger && (
          <>
            <button
              onClick={handleAccept}
              disabled={busy}
              className="flex-1 rounded-lg bg-brand-action px-4 py-2 text-xs font-medium text-white transition hover:bg-brand-action-dark disabled:opacity-60"
            >
              {busy ? "Accepting…" : "Accept"}
            </button>
            <button
              onClick={() => onDecline?.(challenge.id)}
              disabled={busy}
              className="flex-1 rounded-lg border border-brand-edge-strong px-4 py-2 text-xs font-medium text-slate-300 transition hover:border-red-500/60 hover:text-red-300 disabled:opacity-60"
            >
              Decline
            </button>
          </>
        )}
        {isPending && isChallenger && (
          <p className="flex-1 text-center text-xs text-slate-400">
            Waiting for {challenge.opponent_username} to accept…
          </p>
        )}
        {isActive && (
          <button
            onClick={() => onViewProof?.(challenge.id)}
            className="flex-1 rounded-lg bg-brand-action px-4 py-2 text-xs font-medium text-white transition hover:bg-brand-action-dark"
          >
            View rival&apos;s proof
          </button>
        )}
        {challenge.status === "DECLINED" && (
          <p className="flex-1 text-center text-xs text-slate-500">Challenge declined.</p>
        )}
        {isChallenger && onEdit && (
          <button
            onClick={() => onEdit(challenge)}
            aria-label={`Edit ${challenge.title}`}
            className="rounded-lg border border-brand-action px-3 py-2 text-xs font-medium text-brand-action transition hover:bg-brand-action/10"
          >
            Edit
          </button>
        )}
      </div>
    </div>
  );
}
