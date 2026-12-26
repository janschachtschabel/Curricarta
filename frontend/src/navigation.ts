// Where the navigation leads, and for whom. A destination without roles is for
// every account; one with roles for those holding one of them. The server
// refuses the routes' requests anyway: this only keeps the navigation honest.
import type { Role } from "@/api";
import type { IconName } from "@/icons";

export interface Destination {
  /** The route's name. */
  name: string;
  /** The catalogue key of its label. */
  label: string;
  icon: IconName;
  roles?: readonly Role[];
}

export const DESTINATIONS: readonly Destination[] = [
  { name: "start", label: "app.nav.start", icon: "map" },
  { name: "documents", label: "app.nav.documents", icon: "curricula" },
  { name: "search", label: "app.nav.search", icon: "search" },
  { name: "holdings", label: "app.nav.holdings", icon: "holdings" },
  { name: "sources", label: "app.nav.sources", icon: "document" },
  { name: "batches", label: "app.nav.batches", icon: "batches", roles: ["redaktion", "admin"] },
  { name: "settling", label: "app.nav.settling", icon: "settling", roles: ["redaktion", "admin"] },
  { name: "concepts", label: "app.nav.concepts", icon: "concepts", roles: ["redaktion", "admin"] },
  { name: "alignments", label: "app.nav.alignments", icon: "alignments", roles: ["redaktion", "admin"] },
  { name: "lexicon", label: "app.nav.lexicon", icon: "lexicon", roles: ["redaktion", "admin"] },
];

export function visibleDestinations(
  roles: readonly Role[],
  destinations: readonly Destination[] = DESTINATIONS,
): Destination[] {
  return destinations.filter((destination) => !destination.roles || destination.roles.some((role) => roles.includes(role)));
}
