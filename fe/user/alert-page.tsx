import { useEffect, useRef, useState } from 'react';
import { validGoal } from '../src/shared/goal';
import { NOTIFICATION_ACTIONS } from '../src/v2/notifications';
import { USER_POPUP } from './mock-config';
import type { AlertAction, AlertCommand, AlertDetail } from './protocol';
import { Button, GoalCard, Header, Icon, Notice } from './ui';

async function message(command: AlertCommand): Promise<AlertDetail | undefined> {
  const reply = await chrome.runtime.sendMessage(command);
  const detail = reply?.detail;
  if (typeof detail?.goal === 'string' && validGoal(detail.goal) && typeof detail.shown === 'boolean'
    && ['AI', 'FIXED_INTERVAL'].includes(detail.alertType)
    && (detail.action === undefined || NOTIFICATION_ACTIONS.includes(detail.action)
      && typeof detail.acknowledged === 'boolean')
    && (detail.action === 'END_SESSION' ? ['pending', 'delayed', 'confirmed'].includes(detail.endStatus)
      : detail.endStatus === undefined)) return detail;
}

function deliveryMessage(phase: AlertDetail['shownDelivery']) {
  switch (phase) {
    case 'acknowledged': return '서버에 선택 기록을 저장했어요.';
    case 'exhausted': return '기기에 저장했어요. 설정에서 저장을 다시 시도할 수 있어요.';
    case 'rejected': return '기기에 저장했어요. 서버 저장을 확인하지 못했어요.';
    case 'access-blocked': return '기기에 저장했어요. 설정에서 연결 및 동의 상태를 확인해 주세요.';
    case 'privacy-blocked': return '개인정보 보호를 위해 전송을 중지했어요.';
    case 'retry-wait': return '기기에 저장했어요. 서버 확인을 기다리고 있어요. 연결되면 자동으로 다시 보내요.';
    default: return '기기에 저장했어요. 서버 확인을 기다리고 있어요.';
  }
}

export function AlertPage({ viewId }: { viewId: string }) {
  const [detail, setDetail] = useState<AlertDetail>();
  const [loading, setLoading] = useState(true);
  const [selecting, setSelecting] = useState(false);
  const busy = useRef(false);
  const selectionPending = useRef(false);
  const refreshDetail = useRef<() => Promise<void>>(undefined);

  useEffect(() => {
    let live = true;
    async function refresh() {
      if (busy.current) return;
      busy.current = true;
      try {
        const next = await message({ type: 'alert-view', viewId });
        if (live) setDetail(next);
      } catch { if (live) setDetail(undefined); }
      finally { busy.current = false; }
    }
    busy.current = true;
    void message({ type: 'alert-open', viewId }).then(next => {
      if (live) setDetail(next);
    }, () => { if (live) setDetail(undefined); }).finally(() => {
      busy.current = false;
      if (live) setLoading(false);
    });
    refreshDetail.current = refresh;
    const timer = setInterval(() => void refresh(), 1000);
    return () => { live = false; refreshDetail.current = undefined; clearInterval(timer); };
  }, [viewId]);

  const awaitingShown = !!detail && !detail.shown;
  useEffect(() => {
    if (!awaitingShown) return;
    let first = 0, second = 0, live = true;
    function visible() {
      if (document.visibilityState !== 'visible') return;
      cancelAnimationFrame(first);
      cancelAnimationFrame(second);
      first = requestAnimationFrame(() => {
        second = requestAnimationFrame(() => {
          if (!live || document.visibilityState !== 'visible') return;
          if (busy.current) { visible(); return; }
          busy.current = true;
          void message({ type: 'alert-shown', viewId }).then(next => {
            if (live) setDetail(next);
          }, () => { if (live) setDetail(undefined); }).finally(() => { busy.current = false; });
        });
      });
    }
    visible();
    document.addEventListener('visibilitychange', visible);
    return () => {
      live = false;
      cancelAnimationFrame(first);
      cancelAnimationFrame(second);
      document.removeEventListener('visibilitychange', visible);
    };
  }, [viewId, awaitingShown]);

  async function select(action: AlertAction) {
    if (selectionPending.current || !detail?.shown || detail.action) return;
    selectionPending.current = true;
    setSelecting(true);
    try {
      await message({ type: 'alert-select', viewId, action });
    } catch { /* The next view read reflects the current access and saved choice. */ }
    finally {
      // A selection reply may describe a view whose access was withdrawn while the request ran.
      await refreshDetail.current?.();
      selectionPending.current = false;
      setSelecting(false);
    }
  }

  const fixed = detail?.alertType === 'FIXED_INTERVAL';
  const choice = detail?.action === 'RETURN_TO_GOAL' ? '목표로 돌아가기'
    : detail?.action === 'END_SESSION' ? '종료' : '탐색 계속하기';
  return <main className="alert-page">
    <Header />
    <section className="alert-content flow" aria-labelledby="alert-heading">
      <div className="alert-heading flow">
        <span className={`alert-symbol tone--${fixed ? 'info' : 'attention'}`} aria-hidden="true">{detail?.action ? '✓' : fixed ? '◷' : '!'}</span>
        <h1 id="alert-heading">{detail?.action ? '선택 기록' : fixed ? '고정 주기 알림' : detail ? '목표 이탈 알림' : '작업 목표 알림'}</h1>
      </div>
      {detail ? <>
        {!detail.action && <p className="lead">{fixed ? '작업 중간 점검 시간이에요. 처음 설정한 목표를 다시 확인해 보세요.'
          : '최근 탐색이 처음 설정한 목표에서 벗어난 것으로 보여요. 목표를 확인하고 다음 행동을 선택해 주세요.'}</p>}
        <GoalCard goal={detail.goal} />
        {detail.action ? <Notice tone={detail.acknowledged ? 'positive'
          : ['exhausted', 'rejected', 'access-blocked', 'privacy-blocked'].includes(detail.selectionDelivery ?? '') ? 'attention' : 'info'}>
          <strong>선택한 응답 · {choice}</strong>
          <p>{deliveryMessage(detail.selectionDelivery)}</p>
        </Notice> : <>
          <div className="alert-choices" aria-label="작업 목표 확인 후 선택" role="group">
            <Button variant="primary" disabled={!detail.shown || selecting} onClick={() => void select('RETURN_TO_GOAL')}><Icon>↩</Icon>목표로 돌아가기</Button>
            <Button variant="danger" disabled={!detail.shown || selecting} onClick={() => void select('END_SESSION')}><Icon>■</Icon>종료</Button>
          </div>
          <p role="status" className="field-note">{selecting ? '선택을 저장하고 있어요.' : !detail.shown
            ? '알림을 확인하고 있어요.' : '종료를 선택하면 현재 작업의 탐색 기록 수집을 멈춰요.'}</p>
        </>}
        {detail.action === 'RETURN_TO_GOAL' && <p className="field-note">처음 목표를 확인하고 지금 작업을 이어갈 수 있어요.</p>}
        {detail.endStatus && <div className="flow">
          <Notice tone={detail.endStatus === 'confirmed' ? 'positive' : detail.endStatus === 'delayed' ? 'attention' : 'info'}>
            {detail.endStatus === 'confirmed' ? '서버에서 작업 종료를 확인했어요.' : detail.endStatus === 'delayed'
              ? '종료 확인이 지연되고 있어요. 작업 상태에서 다시 확인할 수 있어요.' : '탐색 기록 수집을 멈췄어요. 작업 종료를 확인하고 있어요.'}
          </Notice>
          <a className="field-note" href={chrome.runtime.getURL(USER_POPUP)}>작업 상태 보기</a>
        </div>}
      </> : <Notice tone={loading ? 'info' : 'neutral'}>
        <p>{loading ? '알림을 확인하고 있어요.' : '현재 확인할 수 있는 알림이 없어요.'}</p>
        {!loading && <>
          <p>알림이 만료되었거나 접근을 확인할 수 없어요. 현재 작업을 종료하려면 작업 상태를 열어 주세요.</p>
          <a className="field-note" href={chrome.runtime.getURL(USER_POPUP)}>작업 상태 보기</a>
        </>}
      </Notice>}
    </section>
  </main>;
}
