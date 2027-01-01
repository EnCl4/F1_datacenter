/**
 * The live page of Assetto Corsa (feature 013): the same two views as for F1 23, with parts of
 * its own, because the game gives other values (D11).
 */
import type { LiveView } from "../../Live";
import { Title } from "./common";
import { Driving } from "./Driving";
import { Everything } from "./Everything";

export function AcLive({ view }: { view: LiveView }) {
  return (
    <>
      <Title />
      {view === "drive" ? <Driving /> : <Everything />}
    </>
  );
}
