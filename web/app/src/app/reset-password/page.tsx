import { ResetRequestForm } from '../../components/auth/ResetRequestForm';
import { PlatformBrand } from '../../components/auth/PlatformBrand';

export default function ResetPasswordPage() {
  return <ResetRequestForm brand={<PlatformBrand />} />;
}
