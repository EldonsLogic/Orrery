// @vitest-environment jsdom
import { expect, it } from 'vitest';
import { machineWords } from './machineWords';

it('finds a code in the text and in a name for a screen reader, and leaves out what is marked as a code', () => {
  document.body.innerHTML = `<p>Visit log, 14 March, CR-104, SO-0001, 0.1.0</p><p>visit_log <b>4e5f607182930415</b></p>
    <button aria-label="Open price_list">x</button><small data-code>training_record</small><style>.a_b{}</style>`;
  expect(machineWords(document.body)).toEqual(['visit_log', '4e5f607182930415', 'price_list']);
});
