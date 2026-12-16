import { ResetRequestForm } from '../../components/auth/ResetRequestForm';
import { PlatformBrand } from '../../components/auth/PlatformBrand';
import { PlatformOnly } from '../../components/login/PlatformOnly';

export default function ResetPasswordPage() {
  return <ResetRequestForm brand={<PlatformOnly><PlatformBrand /></PlatformOnly>} />;
}
