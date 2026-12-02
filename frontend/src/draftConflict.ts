// A draft in a form goes on from a row read anew (plan M3a L): a field left as it began takes the value now read, one
// entered stays - and where the row changed that one too, the next save puts the entry in its place: said to the user.

/** Whether `now` changed a field of `began` that the draft changed too, to something else. */
export function bothChanged<T extends object>(draft: T, began: T, now: T): boolean {
  const differs = (one: T, other: T, key: keyof T) => JSON.stringify(one[key]) !== JSON.stringify(other[key]);
  return (Object.keys(draft) as (keyof T)[]).some((key) => differs(draft, began, key) && differs(now, began, key) && differs(draft, now, key));
}
