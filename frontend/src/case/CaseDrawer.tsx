import { useCallback, type RefObject } from "react";
import { Button } from "../ui/Button";
import { Drawer } from "../ui/Drawer";
import { goTo } from "../ui/SectionNav";
import { StatusMessage } from "../ui/StatusMessage";
import { useRequest } from "../useRequest";
import { loadTrialCase, type CaseBriefingData } from "./case";
import { caseParts, CaseRecord } from "./CaseRecord";

type CaseDrawerProps = { trialId: string; onClose: () => void; position: RefObject<number> };

/** The case exactly as this trial used it, even if the server has another version by now. */
export function CaseDrawer({ trialId, onClose, position }: CaseDrawerProps) {
  const load = useCallback((signal: AbortSignal) => loadTrialCase(trialId, signal), [trialId]);
  const { state, retry, container } = useRequest<CaseBriefingData, HTMLDivElement>(load);
  return (
    <Drawer title="Case record" onClose={onClose} position={position} ready={state.status === "ready"}>
      <div ref={container} tabIndex={-1}>
        {state.status === "loading" && (
          <StatusMessage kind="loading">Loading the case record…</StatusMessage>
        )}
        {state.status === "error" && (
          <>
            <StatusMessage kind="error">
              The case record couldn’t be loaded. Check your connection, then try again.
            </StatusMessage>
            <Button onClick={retry}>Try again</Button>
          </>
        )}
        {state.status === "ready" && (
          <>
            <p className="drawer-lead">{state.data.charge_sheet.title}</p>
            <p>{state.data.question}</p>
            <p className="note">This is the version that the participants of this trial were given.</p>
            <nav className="drawer-jumps" aria-label="Parts of the case record">
              {caseParts.map(({ id, name }) => (
                <button key={id} type="button" onClick={() => goTo(id)}>
                  {name}
                </button>
              ))}
            </nav>
            <CaseRecord data={state.data} shown={["Question"]} />
          </>
        )}
      </div>
    </Drawer>
  );
}
