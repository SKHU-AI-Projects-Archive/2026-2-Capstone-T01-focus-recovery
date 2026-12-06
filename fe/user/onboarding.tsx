import { useState, type FormEvent } from 'react';
import { normalizeGoal, validGoal } from '../src/shared/goal';
import { Button, Icon, Notice } from './ui';

export function LoginScreen({ accountMismatch, busy, pending, onLogin }: {
  accountMismatch: boolean; busy: boolean; pending: boolean; onLogin: (token: string) => void;
}) {
  function authenticate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const token = new FormData(form).get('credential');
    form.reset();
    if (typeof token === 'string') onLogin(token.trim());
  }

  return <>
    <p className="lead">처음 정한 목표를 잊지 않도록 도와드려요. 웹 탐색이 목표에서 벗어난 것으로 판단되면 처음 목표를 다시 보여 드려요.</p>
    {accountMismatch && <Notice tone="attention">기존 작업을 시작한 계정으로 다시 인증해 주세요.</Notice>}
    <form className="flow" onSubmit={authenticate}>
      <div className="field">
        <label htmlFor="credential">인증 정보</label>
        <input id="credential" name="credential" type="password" autoComplete="off" spellCheck={false}
          aria-describedby="credential-help" required disabled={busy} />
        <p className="field-note" id="credential-help">테스트용으로 전달받은 인증 정보를 입력해 주세요.</p>
      </div>
      <Button type="submit" variant="primary" disabled={busy} pending={pending}>{pending ? '인증 확인 중…' : '인증하기'}</Button>
    </form>
  </>;
}

export function ConsentScreen({ disabled, pending, onAgree }: {
  disabled: boolean; pending: boolean; onAgree: () => void;
}) {
  const [checked, setChecked] = useState(false);
  return <form className="flow" onSubmit={event => { event.preventDefault(); if (checked && !disabled) onAgree(); }}>
    <p className="lead" id="consent-description">처음 정한 목표와 탐색 내용을 비교하기 위해 탐색 기록을 사용해요.</p>
    <dl className="facts consent-facts">
      <div><dt>범위</dt><dd>이 기기의 테스트 서버에서 허용된 예제 페이지만 기록해요.</dd></div>
      <div><dt>항목</dt><dd>페이지 주소·제목·본문, 방문 시각, 활성 체류시간, 탭 전환</dd></div>
    </dl>
    <p className="field-note">동의한 뒤 작업을 시작하면 수집해요. 일반 웹사이트와 입력 내용은 수집 범위에서 제외돼요. 작업을 종료하거나 설정에서 동의를 철회하면 수집을 멈춰요.</p>
    <label className="checkbox">
      <input type="checkbox" checked={checked} disabled={disabled} aria-describedby="consent-description"
        onChange={event => setChecked(event.currentTarget.checked)} />
      <span>탐색 기록 수집에 동의합니다.</span>
    </label>
    <Button type="submit" variant="primary" disabled={!checked || disabled} pending={pending}>
      {pending ? '동의 저장 중…' : '동의하고 계속하기'}
    </Button>
  </form>;
}

export function GoalScreen({ goal, setGoal, busy, pending, onStart }: {
  goal: string; setGoal: (value: string) => void; busy: boolean; pending: boolean; onStart: () => void;
}) {
  const size = normalizeGoal(goal).length;
  const valid = validGoal(goal);
  return <form className="flow" onSubmit={event => { event.preventDefault(); if (valid && !busy) onStart(); }}>
    <div className="field">
      <label htmlFor="goal" className="visually-hidden">작업 목표</label>
      <textarea id="goal" value={goal} rows={3} onChange={event => setGoal(event.currentTarget.value)}
        aria-describedby="goal-length" aria-invalid={size > 0 && !valid} disabled={busy}
        placeholder="예: 자전거 대여 기록 분석을 위한 공공데이터 조사" />
      <div className="field-note goal-count" id="goal-length">
        <span>{size > 150 ? '목표를 150자 이하로 줄여 주세요.'
          : size > 0 && size < 5 ? '목표를 5자 이상 입력해 주세요.' : '앞뒤 공백을 제외하고 5~150자'}</span>
        <span>{size} / 150</span>
      </div>
    </div>
    <Button type="submit" variant="primary" disabled={busy || !valid} pending={pending}>
      {!pending && <Icon>▶</Icon>}{pending ? '시작 요청 중…' : '작업 시작'}
    </Button>
  </form>;
}
