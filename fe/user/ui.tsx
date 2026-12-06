import type { ButtonHTMLAttributes, ReactNode } from 'react';
import mark from './assets/brand.svg';
import type { UserSnapshot } from './protocol';

type Tone = 'neutral' | 'positive' | 'attention' | 'error' | 'info';

export function Header() {
  return <header className="site-header">
    <div className="brand"><img src={mark} width="28" height="28" alt="" />Focus Recovery</div>
    <span className="environment">테스트 환경</span>
  </header>;
}

export function Button({ variant = 'secondary', pending, children, type = 'button', disabled, ...props }: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'secondary' | 'danger'; pending?: boolean;
}) {
  return <button {...props} type={type} className={`button button--${variant}`} disabled={disabled || pending} aria-busy={pending || undefined}>
    {children}
  </button>;
}

export function Icon({ children }: { children: string }) {
  return <span className="icon" aria-hidden="true">{children}</span>;
}

export function StatusBadge({ tone = 'neutral', icon, children }: { tone?: Tone; icon?: string; children: ReactNode }) {
  return <span className={`status-badge tone--${tone}`}>{icon && <Icon>{icon}</Icon>}<span>{children}</span></span>;
}

export function Notice({ tone = 'info', role = 'status', children }: { tone?: Tone; role?: 'alert' | 'status'; children: ReactNode }) {
  return <div className={`notice tone--${tone}`} role={role}>{children}</div>;
}

export function GoalCard({ goal, label = '최초 작업 목표' }: { goal: string; label?: string }) {
  return <div className="goal-card">
    <p className="goal-label"><Icon>◎</Icon>{label}</p>
    <p className="goal-text">{goal}</p>
  </div>;
}

export const connectionLabels: Record<UserSnapshot['connection'], string> = {
  unverified: '확인 전',
  verified: '연결됨',
  stale: '다시 확인 필요',
  unreachable: '연결을 확인해 주세요',
  'auth-required': '다시 인증 필요',
  denied: '접근 권한 확인 필요',
};
