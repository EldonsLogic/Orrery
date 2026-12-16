import { BrandedLogin } from '../../components/login/BrandedLogin';
import { PlatformBrand } from '../../components/auth/PlatformBrand';

export default function LoginPage() {
  return <BrandedLogin platformBrand={<PlatformBrand />} />;
}
