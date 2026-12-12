import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import Dashboard from "./components/Dashboard";
import { SwordsIcon } from "./components/icons";
import { parseAuthDeepLink } from "./lib/deepLink";
import { shouldAttemptRefresh } from "./lib/apiRetry";

type View =
  | "landing"
  | "login"
  | "verify-email"
  | "forgot-password"
  | "reset-password"
  | "onboarding"
  | "dashboard"
  | "routines";

interface Routine {
  id: string;
  title: string;
  time: string;
  frequency: string;
  notes: string;
  category?: string;
  xp?: number;
  completed?: boolean;
}

const TIMEZONES = [
  "UTC",
  "America/New_York",
  "America/Chicago",
  "America/Denver",
  "America/Los_Angeles",
  "Europe/London",
  "Europe/Paris",
  "Europe/Berlin",
  "Asia/Tokyo",
  "Asia/Shanghai",
  "Asia/Kolkata",
  "Australia/Sydney",
];

/* ------------------------------------------------------------------ */
/* Shared brand-palette building blocks                                */
/* ------------------------------------------------------------------ */

const inputCls =
  "w-full rounded-lg border border-brand-edge bg-brand-base px-4 py-3 text-white placeholder-slate-400";

const actionBtnCls =
  "w-full rounded-lg bg-brand-action px-6 py-3 font-medium text-white transition-colors hover:bg-brand-action-dark disabled:opacity-60";

const accentBtnCls =
  "w-full rounded-lg bg-brand-accent px-6 py-3 font-medium text-brand-base transition-colors hover:bg-brand-accent-soft disabled:opacity-60";

function Screen({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle: string;
  children: ReactNode;
}) {
  return (
    <div className="min-h-screen bg-brand-base text-slate-100">
      <main className="mx-auto flex max-w-md flex-col px-6 py-16 sm:py-24">
        <div className="rounded-2xl border border-brand-edge bg-brand-surface p-6 sm:p-8">
          <p className="text-xs text-slate-400">Real-Life Rivals</p>
          <h1 className="mt-2 text-3xl font-medium text-white">{title}</h1>
          <p className="mt-2 text-sm text-slate-400">{subtitle}</p>
          <div className="mt-8 space-y-4">{children}</div>
        </div>
      </main>
    </div>
  );
}

function StatusMessages({ error, message }: { error: string | null; message: string | null }) {
  return (
    <>
      {error && (
        <p className="mt-4 rounded-lg border border-red-500/40 bg-red-500/10 px-4 py-3 text-sm text-red-300">
          {error}
        </p>
      )}
      {message && (
        <p className="mt-4 rounded-lg border border-brand-accent bg-brand-accent/10 px-4 py-3 text-sm font-medium text-brand-accent">
          {message}
        </p>
      )}
    </>
  );
}

/* ------------------------------------------------------------------ */

export default function App() {
  const [view, setView] = useState<View>("landing");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [token, setToken] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Onboarding state
  const [fullName, setFullName] = useState("");
  const [onboardUsername, setOnboardUsername] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [timezone, setTimezone] = useState("UTC");
  const [avatarId, setAvatarId] = useState("");

  // Routines view state
  const [routines, setRoutines] = useState<Routine[]>([]);
  const [routineTitle, setRoutineTitle] = useState("");
  const [routineTime, setRoutineTime] = useState("08:00");
  const [routineFrequency, setRoutineFrequency] = useState("daily");
  const [routinesBusy, setRoutinesBusy] = useState(false);

  const api = async (path: string, body?: unknown, method?: string, retried = false) => {
    const res = await fetch(path, {
      method: method ?? (body ? "POST" : "GET"),
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
      credentials: "include",
    });
    if (shouldAttemptRefresh(res.status, path, retried)) {
      const refresh = await fetch("/auth/refresh", { method: "POST", credentials: "include" });
      if (refresh.ok) return api(path, body, method, true);
      setView("login");
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      if (res.status === 503) {
        throw new Error("Database not connected. Check your Supabase credentials / network.");
      }
      throw new Error((data as { detail?: string }).detail || `Request failed (${res.status})`);
    }
    return data;
  };

  // Session check — land straight on the dashboard if a session already exists.
  useEffect(() => {
    let cancelled = false;
    const link = parseAuthDeepLink(window.location.pathname, window.location.search);
    if (link.view) {
      setToken(link.token);
      setView(link.view);
      return;
    }
    const check = async () => {
      try {
        const res = await fetch("/auth/me", { credentials: "include" });
        if (!res.ok || cancelled) return;
        const data = await res.json().catch(() => ({}));
        if (data?.user) {
          setView(data.user.profile_setup_complete === false ? "onboarding" : "dashboard");
        }
      } catch {
        /* not logged in — stay on landing */
      }
    };
    check();
    return () => {
      cancelled = true;
    };
  }, []);

  // The standalone Routines view uses the server as the source of truth.
  useEffect(() => {
    if (view !== "routines") return;
    let cancelled = false;
    api("/routines")
      .then((data) => {
        if (!cancelled && Array.isArray(data)) setRoutines(data);
      })
      .catch(() => {
        if (!cancelled) setError("Could not load routines.");
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view]);

  const handleLogin = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const data = await api("/auth/login", { email, password });
      if (data.user?.profile_setup_complete === false) {
        setOnboardUsername(data.user?.username || "");
        setView("onboarding");
      } else {
        setView("dashboard");
      }
      setEmail("");
      setPassword("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setBusy(false);
    }
  };

  const handleVerifyEmail = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const data = await api("/auth/verify-email", { token });
      setMessage(data.message ?? "Email verified");
      setView("login");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Verification failed");
    } finally {
      setBusy(false);
    }
  };

  const handleForgotPassword = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const data = await api("/auth/forgot-password", { email });
      setMessage(data.message ?? "Password reset email sent");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to send reset email");
    } finally {
      setBusy(false);
    }
  };

  const handleResetPassword = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const data = await api("/auth/reset-password", { token, password });
      setMessage(data.message ?? "Password reset successfully");
      setView("login");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reset failed");
    } finally {
      setBusy(false);
    }
  };

  const handleOnboarding = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const data = await api("/auth/onboarding", {
        full_name: fullName,
        username: onboardUsername,
        new_password: newPassword,
        timezone: timezone,
        avatar_id: avatarId || null,
      });
      setMessage(data.message ?? "Onboarding complete!");
      setView("dashboard");
      setFullName("");
      setOnboardUsername("");
      setNewPassword("");
      setTimezone("UTC");
      setAvatarId("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Onboarding failed");
    } finally {
      setBusy(false);
    }
  };

  const handleCreateRoutine = async (e: FormEvent) => {
    e.preventDefault();
    setRoutinesBusy(true);
    setError(null);
    setMessage(null);
    try {
      const data = await api("/routines", {
        title: routineTitle,
        time: routineTime,
        frequency: routineFrequency,
        category: "health",
        xp: 25,
      });
      setRoutines((prev) => (Array.isArray(data) ? [...prev, ...data] : [...prev, data]));
      setMessage(`Routine "${data?.title ?? routineTitle}" added.`);
      setRoutineTitle("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add routine");
    } finally {
      setRoutinesBusy(false);
    }
  };

  /* ---------------------------------------------------------------- */
  /* Onboarding                                                        */
  /* ---------------------------------------------------------------- */
  if (view === "onboarding") {
    return (
      <Screen
        title="Set up your profile"
        subtitle="Complete your setup to start competing"
      >
        <form className="space-y-4" onSubmit={handleOnboarding}>
          <input
            type="text"
            required
            aria-label="Full name"
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            placeholder="Full name"
            className={inputCls}
          />
          <input
            type="text"
            required
            minLength={3}
            maxLength={30}
            aria-label="Username"
            value={onboardUsername}
            onChange={(e) => setOnboardUsername(e.target.value)}
            placeholder="Username"
            className={inputCls}
          />
          <input
            type="password"
            required
            minLength={8}
            aria-label="New password"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            placeholder="New password (min 8 chars)"
            className={inputCls}
          />
          <select aria-label="Timezone" value={timezone} onChange={(e) => setTimezone(e.target.value)} className={inputCls}>
            {TIMEZONES.map((tz) => (
              <option key={tz} value={tz}>{tz}</option>
            ))}
          </select>
          <input
            type="text"
            aria-label="Avatar ID (optional)"
            value={avatarId}
            onChange={(e) => setAvatarId(e.target.value)}
            placeholder="Avatar ID (optional)"
            className={inputCls}
          />
          <button type="submit" disabled={busy} className={accentBtnCls}>
            {busy ? "Saving…" : "Complete Setup"}
          </button>
        </form>
        <StatusMessages error={error} message={message} />
      </Screen>
    );
  }

  /* ---------------------------------------------------------------- */
  /* Login                                                             */
  /* ---------------------------------------------------------------- */
  if (view === "login") {
    return (
      <Screen title="Log in" subtitle="Sign in to your Real-Life Rivals account">
        <form className="space-y-4" onSubmit={handleLogin}>
          <input
            type="email"
            required
            aria-label="Email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@example.com"
            className={inputCls}
          />
          <input
            type="password"
            required
            aria-label="Password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Password"
            className={inputCls}
          />
          <button type="submit" disabled={busy} className={actionBtnCls}>
            {busy ? "Logging in…" : "Log in"}
          </button>
        </form>
        <StatusMessages error={error} message={message} />
        <div className="flex gap-4 text-sm">
          <button className="text-slate-400 underline hover:text-brand-accent" onClick={() => setView("forgot-password")}>
            Forgot password
          </button>
          <button className="text-slate-400 underline hover:text-brand-accent" onClick={() => setView("verify-email")}>
            Verify email
          </button>
        </div>
        <button className="text-sm text-slate-400 underline hover:text-brand-accent" onClick={() => setView("landing")}>
          Back to home
        </button>
      </Screen>
    );
  }

  /* ---------------------------------------------------------------- */
  /* Verify email                                                      */
  /* ---------------------------------------------------------------- */
  if (view === "verify-email") {
    return (
      <Screen
        title="Verify your email"
        subtitle="Enter the verification token from your email to activate your account"
      >
        <form className="space-y-4" onSubmit={handleVerifyEmail}>
          <input
            type="text"
            required
            aria-label="Verification token"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            placeholder="Verification token"
            className={inputCls}
          />
          <button type="submit" disabled={busy} className={accentBtnCls}>
            {busy ? "Verifying…" : "Verify email"}
          </button>
        </form>
        <StatusMessages error={error} message={message} />
        <button className="text-sm text-slate-400 underline hover:text-brand-accent" onClick={() => setView("login")}>
          Back to login
        </button>
      </Screen>
    );
  }

  /* ---------------------------------------------------------------- */
  /* Forgot password                                                   */
  /* ---------------------------------------------------------------- */
  if (view === "forgot-password") {
    return (
      <Screen title="Forgot password" subtitle="Enter your email and we will send a reset link">
        <form className="space-y-4" onSubmit={handleForgotPassword}>
          <input
            type="email"
            required
            aria-label="Email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@example.com"
            className={inputCls}
          />
          <button type="submit" disabled={busy} className={actionBtnCls}>
            {busy ? "Sending…" : "Send reset link"}
          </button>
        </form>
        <StatusMessages error={error} message={message} />
        <button className="text-sm text-slate-400 underline hover:text-brand-accent" onClick={() => setView("login")}>
          Back to login
        </button>
      </Screen>
    );
  }

  /* ---------------------------------------------------------------- */
  /* Reset password                                                    */
  /* ---------------------------------------------------------------- */
  if (view === "reset-password") {
    return (
      <Screen title="Reset password" subtitle="Enter your reset token and choose a new password">
        <form className="space-y-4" onSubmit={handleResetPassword}>
          <input
            type="text"
            required
            aria-label="Reset token"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            placeholder="Reset token"
            className={inputCls}
          />
          <input
            type="password"
            required
            minLength={8}
            aria-label="New password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="New password (min 8 chars)"
            className={inputCls}
          />
          <button type="submit" disabled={busy} className={accentBtnCls}>
            {busy ? "Resetting…" : "Reset password"}
          </button>
        </form>
        <StatusMessages error={error} message={message} />
        <button className="text-sm text-slate-400 underline hover:text-brand-accent" onClick={() => setView("login")}>
          Back to login
        </button>
      </Screen>
    );
  }

  /* ---------------------------------------------------------------- */
  /* Routines (standalone view)                                        */
  /* ---------------------------------------------------------------- */
  if (view === "routines") {
    return (
      <div className="min-h-screen bg-brand-base text-slate-100">
        <main className="mx-auto max-w-2xl px-6 py-16 sm:py-24">
          <h1 className="text-3xl font-medium text-white">Your routines</h1>
          <p className="mt-2 text-sm text-slate-400">
            Add daily routines like "wake up at 5" and track them
          </p>

          <form
            className="mt-8 space-y-4 rounded-xl border border-brand-edge bg-brand-surface p-6"
            onSubmit={handleCreateRoutine}
          >
            <h2 className="text-lg font-medium text-white">Add routine</h2>
            <input
              type="text"
              required
              aria-label="Routine title"
              value={routineTitle}
              onChange={(e) => setRoutineTitle(e.target.value)}
              placeholder="Routine title (e.g. Wake up at 05:00)"
              className={inputCls}
            />
            <div className="grid gap-4 sm:grid-cols-2">
              <input aria-label="Routine time" type="time" required value={routineTime} onChange={(e) => setRoutineTime(e.target.value)} className={inputCls} />
              <select aria-label="Routine frequency" value={routineFrequency} onChange={(e) => setRoutineFrequency(e.target.value)} className={inputCls}>
                <option value="daily">Daily</option>
                <option value="weekly">Weekly</option>
                <option value="monthly">Monthly</option>
              </select>
            </div>
            <button type="submit" disabled={routinesBusy} className={accentBtnCls}>
              {routinesBusy ? "Adding…" : "Add routine"}
            </button>
          </form>

          <StatusMessages error={error} message={message} />

          <div className="mt-8 space-y-3">
            {routines.length === 0 && <p className="text-sm text-slate-400">No routines yet</p>}
            {routines.map((r) => (
              <div key={r.id} className="rounded-lg border border-brand-edge bg-brand-surface p-4">
                <p className="font-medium text-white">{r.title}</p>
                <p className="mt-1 text-sm text-slate-400">
                  {r.time} · {r.frequency}
                </p>
              </div>
            ))}
          </div>

          <button className="mt-8 text-sm text-slate-400 underline hover:text-brand-accent" onClick={() => setView("landing")}>
            Back to home
          </button>
        </main>
      </div>
    );
  }

  /* ---------------------------------------------------------------- */
  /* Dashboard                                                         */
  /* ---------------------------------------------------------------- */
  if (view === "dashboard") {
    return <Dashboard onNavigate={(v) => setView(v as View)} />;
  }

  /* ---------------------------------------------------------------- */
  /* Landing page                                                      */
  /* ---------------------------------------------------------------- */
  return (
    <div className="min-h-screen bg-brand-base text-slate-100">
      <header className="border-b border-brand-edge bg-brand-surface">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-brand-edge bg-brand-base text-brand-accent">
              <SwordsIcon size={18} />
            </div>
            <span className="text-base font-medium text-white">Real-Life Rivals</span>
          </div>
          <button
            onClick={() => setView("login")}
            className="rounded-lg bg-brand-action px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-brand-action-dark"
          >
            Log in
          </button>
        </div>
      </header>

      <main className="mx-auto grid max-w-6xl items-center gap-12 px-6 py-20 lg:grid-cols-2 lg:py-28">
        <div className="max-w-xl">
          <p className="text-sm font-medium text-brand-accent">
            Multiplayer real-world challenges
          </p>
          <h1 className="mt-4 text-5xl font-medium leading-[1.05] text-white sm:text-6xl">
            Level up your real life
          </h1>
          <p className="mt-6 text-lg leading-8 text-slate-300">
            Real-Life Rivals turns everyday activities, habits, and productivity into friendly
            competition. Build routines, take on daily challenges, submit proof, earn XP, and go
            head-to-head with a rival on a shared leaderboard.
          </p>
          <div className="mt-10 flex flex-wrap items-center gap-3">
            <button
              onClick={() => setView("login")}
              className="rounded-lg bg-brand-action px-6 py-3 font-medium text-white transition-colors hover:bg-brand-action-dark"
            >
              Enter the arena
            </button>
            <a
              href="#how"
              className="rounded-lg border border-brand-edge bg-brand-surface px-6 py-3 font-medium text-slate-200 transition-colors hover:border-brand-edge-strong hover:text-white"
            >
              How it works
            </a>
          </div>
        </div>

        <aside
          aria-hidden="true"
          className="w-full rounded-2xl border border-brand-edge bg-brand-surface p-6"
        >
          <div className="flex items-start justify-between gap-4">
            <div>
              <p className="text-xs text-slate-400">Today</p>
              <p className="mt-1 text-base font-medium text-white">Morning run</p>
            </div>
            <span className="text-sm font-medium tabular-nums text-brand-accent">+50 XP</span>
          </div>
          <div className="mt-6 h-2 rounded-md bg-brand-edge">
            <div className="h-full w-3/4 rounded-md bg-brand-accent" />
          </div>
          <div className="mt-2 flex items-center justify-between text-xs tabular-nums text-slate-400">
            <span>1,240 XP</span>
            <span>Level 4</span>
          </div>
          <div className="mt-6 space-y-3 border-t border-brand-edge pt-5">
            <div className="flex items-center justify-between text-sm">
              <span className="text-slate-200">
                <span className="mr-3 tabular-nums text-slate-400">1</span>You
              </span>
              <span className="tabular-nums text-brand-accent">1,240 XP</span>
            </div>
            <div className="flex items-center justify-between text-sm">
              <span className="text-slate-300">
                <span className="mr-3 tabular-nums text-slate-400">2</span>Rival
              </span>
              <span className="tabular-nums text-slate-300">980 XP</span>
            </div>
          </div>
        </aside>
      </main>

      <section id="how" className="mx-auto max-w-6xl px-6 py-20">
        <h2 className="text-3xl font-medium text-white">How it works</h2>
        <div className="mt-10 grid gap-x-12 sm:grid-cols-2">
          {[
            ["Daily challenges", "Small real-world goals you can take on and track to the finish line."],
            ["Photo proof", "Submit a photo, text, or link as proof and let your rival verify it."],
            ["XP and streaks", "Earn XP, keep streaks alive, and level up through the season."],
            ["Rival duels", "Challenge one opponent head-to-head and settle it with verified proof."],
            ["Personal biometrics", "Log height, weight, and target to see your BMI update live."],
            ["Seasons", "Recurring competitions with final rankings and trophies."],
          ].map(([title, body]) => (
            <div key={title} className="border-t border-brand-edge py-5">
              <h3 className="text-base font-medium text-white">{title}</h3>
              <p className="mt-1 text-sm text-slate-400">{body}</p>
            </div>
          ))}
        </div>
      </section>

      <section id="join" className="mx-auto max-w-6xl px-6 py-20">
        <h2 className="text-3xl font-medium text-white">Start with today&rsquo;s routine</h2>
        <p className="mt-4 max-w-xl text-slate-400">
          This instance is private — sign in with the account your rival group gave you
        </p>
        <button
          onClick={() => setView("login")}
          className="mt-8 rounded-lg bg-brand-action px-6 py-3 font-medium text-white transition-colors hover:bg-brand-action-dark"
        >
          Log in to your account
        </button>
      </section>

      <footer className="border-t border-brand-edge bg-brand-surface">
        <div className="mx-auto max-w-6xl px-6 py-8 text-xs text-slate-400">
          Real-Life Rivals — private instance
        </div>
      </footer>
    </div>
  );
}
