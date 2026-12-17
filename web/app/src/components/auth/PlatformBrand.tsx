import { BrandLockup } from '../shell/BrandLockup';
import styles from './Auth.module.css';

/** The platform lockup heading a signed-out card. Server component: pages pass it down as a prop. */
export function PlatformBrand() {
  return <BrandLockup className={styles.lockup} />;
}
