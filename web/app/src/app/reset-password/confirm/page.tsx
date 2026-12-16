import { ResetConfirmForm } from '../../../components/auth/ResetConfirmForm';
import { PlatformBrand } from '../../../components/auth/PlatformBrand';
import { PlatformOnly } from '../../../components/login/PlatformOnly';

export default function ResetConfirmPage() {
  return <ResetConfirmForm brand={<PlatformOnly><PlatformBrand /></PlatformOnly>} />;
}
