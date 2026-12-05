import { chipTitle, formatChange, formatZ } from '$contexts/sitt/format';
import type { TickerChip } from '$contexts/sitt/types';
import { cx } from '$shared/ui/cx';
import s from './MacroTicker.module.css';

interface Props {
  chips: readonly TickerChip[] | null;
}

/**
 * Every macro and global input as a chip, measured since the 15:30 IST close.
 *
 * Colour means one thing only: green helps Indian equities, red hurts them
 * (crude, yields and USD/INR going up are red). Grey is stale. A chip whose
 * move is beyond 2σ of the same window over 20 sessions pulses.
 */
export default function MacroTicker({ chips }: Props) {
  if (!chips) {
    return (
      <div className={s.strip} aria-busy="true">
        <span className={s.empty}>Loading macro inputs…</span>
      </div>
    );
  }
  return (
    <ul className={s.strip} aria-label="Macro and global inputs since the 15:30 IST close">
      {chips.map((chip) => (
        <li
          key={chip.key}
          className={cx(s.chip, chip.stale ? s.stale : s[chip.tone], chip.flash && s.flash)}
          title={chipTitle(chip)}
        >
          <span className={s.label}>{chip.label}</span>
          <span className={s.change}>{formatChange(chip.change, chip.unit)}</span>
          {chip.zscore !== null && !chip.stale ? (
            <span className={s.z}>{formatZ(chip.zscore)}</span>
          ) : null}
          {chip.stale ? <span className={s.badge}>stale</span> : null}
        </li>
      ))}
    </ul>
  );
}
