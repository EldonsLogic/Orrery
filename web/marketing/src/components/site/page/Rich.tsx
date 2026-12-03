import { Fragment } from 'react';
import { richParts } from '../../../site/rich';

/** Renders page copy: <bdi> kept (so Seshna and Sesh isolate inside Arabic), everything else escaped as text. */
export function Rich({ text }: { text: string }) {
  return <>{richParts(text).map((p, i) => <Fragment key={i}>{p.bdi ? <bdi>{p.text}</bdi> : p.text}</Fragment>)}</>;
}
