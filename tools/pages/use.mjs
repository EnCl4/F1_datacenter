// `use`: every action that verification.md gives to it, in three tabs side by side, and then
// the notes of deleted drives (feature 009) in one.
import { kit } from "./kit.mjs";
import { carChecks } from "./use_car.mjs";
import { chooseChecks, theme } from "./use_choose.mjs";
import { deleteChecks } from "./use_delete.mjs";
import { gameChecks } from "./use_games.mjs";
import { homeChecks } from "./use_home.mjs";
import { notesChecks } from "./use_notes.mjs";
import { lapChecks, replayChecks } from "./use_lap.mjs";
import { liveChecks } from "./use_live.mjs";

export async function use(context) {
  context.started = Date.now();
  // The drives that stand for a kind must be there; without them nothing is worth checking.
  if (!context.drives.race || !context.drives.trial) {
    return context.report.line("not run", "use", "the library needs a race and a time trial with full laps");
  }
  const tab = async (...groups) => {
    const k = await kit(context);
    for (const group of groups) await group(context, k);
    await k.tab.close();
  };
  await Promise.all([
    theme(context).then(() => tab(chooseChecks, homeChecks, gameChecks)),
    tab(lapChecks, carChecks),
    // Deleting goes last: its repeats fill what is left of the minute.
    tab(replayChecks).then(() => deleteChecks(context)),
  ]);
  // Alone: it times a page, and starts library servers of its own.
  await notesChecks(context);
  // Alone too: it counts the pictures per second.
  await liveChecks(context);
}
