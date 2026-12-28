/** Why the server didn't start a trial, or wouldn't start one now. */
export function refusal(code: string): string {
  switch (code) {
    case "case_assets_missing":
    case "case_assets_invalid":
      return "The trial wasn’t started, because the approved case files aren’t available on this server.";
    case "storage_unavailable":
      return "The trial wasn’t started, because it can’t be saved right now. Try again in a moment.";
    case "tribunal_busy":
      return "Another trial is running. Try again when it has finished.";
    case "try_again":
      return "Your other trial has just finished. Start again if you still want a new one.";
    case "budget_refused":
      return "There isn’t enough budget left for this trial. Choose cheaper models, or ask the owner.";
    case "trial_limit_reached":
      return "You have started as many trials as one day allows. Try again tomorrow.";
    case "live_models_unavailable":
      return "Real models can’t be used now, so no trial was started.";
    default:
      return "The trial wasn’t started, because of a problem on the server. Try again in a moment.";
  }
}
