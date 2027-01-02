import { useState } from "react";
import { formatPercent } from "../lib/format";
import type { Drill as DrillData, DrillRun } from "../lib/types";

interface DrillProps {
  drill: DrillData;
  reference: string;
}

function steps(run: DrillRun, reviewFailsAt: number): string[] {
  const start = run.fault_starts ?? 1;
  const list = [
    `Answers 1 to ${start - 1}: all good. The alarm stays quiet.`,
    `From answer ${start}: 1 in ${run.every} is damaged.`,
  ];
  if (run.caught_by === "alarm") {
    list.push(`Answer ${run.caught_at}: the alarm goes off. ${run.reason}.`);
    return list;
  }
  list.push(
    `Answers ${start} to ${run.answers}: ${run.injected} are wrong. The alarm saw nothing, because they have the right format and real quotes.`,
  );
  list.push(
    run.caught_by === "review"
      ? `Answer ${run.caught_at}: a person checks 50 at random. ${run.reason}.`
      : `Answer ${run.answers}: a person checks 50 at random. Too few are wrong to demote; it takes ${reviewFailsAt}.`,
  );
  return list;
}

function Timeline({ run }: { run: DrillRun }) {
  const start = (((run.fault_starts ?? 1) - 1) / run.answers) * 100;
  const end = ((run.caught_at ?? run.answers) / run.answers) * 100;
  const label = run.caught_at
    ? `Faults start at answer ${run.fault_starts} and are caught at answer ${run.caught_at} of ${run.answers}.`
    : `Faults start at answer ${run.fault_starts} and are never caught in ${run.answers} answers.`;
  return (
    <div className="drill-line" role="img" aria-label={label}>
      <div className="drill-good" style={{ width: `${start}%` }} />
      <div className="drill-faulty" style={{ width: `${Math.max(1, end - start)}%` }} />
    </div>
  );
}

export function Drill({ drill, reference }: DrillProps) {
  const faults = drill.runs.filter((run) => run.injected > 0);
  const healthy = drill.runs.find((run) => run.injected === 0);
  const [chosen, setChosen] = useState(faults[0]?.id ?? "");
  const [shown, setShown] = useState<DrillRun | null>(null);

  return (
    <section className="panel stack-md" aria-labelledby="drill-title">
      <div className="board-card-head">
        <h2 id="drill-title" className="drill-title">
          Inject bad data
        </h2>
        <span className="badge badge-info">Simulated</span>
      </div>

      <p className="drill-text">
        Suppose our model had been promoted for patient outcome. This drill takes {faults[0]?.answers ?? 0} of its
        good answers, damages some on purpose, and shows which safety check notices. It says nothing about how accurate
        the model is.
        {healthy && healthy.caught_by === null && " With nothing damaged, there was no false alarm."}
      </p>

      <form
        className="stack-md"
        onSubmit={(event) => {
          event.preventDefault();
          setShown(faults.find((run) => run.id === chosen) ?? null);
        }}
      >
        <fieldset className="drill-choices">
          <legend className="meta-label">What goes wrong</legend>
          {faults.map((run) => (
            <label key={run.id}>
              <input
                type="radio"
                name="fault"
                value={run.id}
                checked={chosen === run.id}
                onChange={() => {
                  setChosen(run.id);
                  setShown(null);
                }}
              />
              {run.name} (1 in {run.every})
            </label>
          ))}
        </fieldset>
        <div>
          <button type="submit" className="btn btn-primary">
            Inject bad data
          </button>
        </div>
      </form>

      <div role="status" className={shown ? "stack-sm" : undefined}>
        {shown && (
          <>
            <Timeline run={shown} />
            <ol className="drill-steps">
              {steps(shown, drill.review_fails_at).map((step) => (
                <li key={step}>{step}</li>
              ))}
            </ol>
            <p className={`notice ${shown.caught_by ? "notice-ok" : "notice-bad"} drill-text`}>
              <strong>{shown.caught_by ? `Caught by the ${shown.caught_by}.` : "Not caught."}</strong>{" "}
              {shown.caught_by
                ? `The task is demoted, and ${reference} answers it again.`
                : "The task would stay promoted while it gives wrong answers."}
              {shown.catch_chance !== null &&
                ` One review catches this fault ${formatPercent(shown.catch_chance)} of the time.`}
            </p>
          </>
        )}
      </div>
    </section>
  );
}
