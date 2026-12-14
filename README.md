# A Django Rest Framework (DRF) based API set for people to use (Fake Instagram API). Specially for people in Iran when the Internet is restricted.

## استقرار روی VPS

به Docker Engine، افزونهٔ Docker Compose v2 و Git نیاز داری. Django با Gunicorn اجرا می‌شود،
PostgreSQL داده‌ها را نگه می‌دارد و Nginx داخلی درخواست‌ها، فایل‌های استاتیک و تصاویر را مدیریت می‌کند.
فقط Nginx داخلی روی میزبان پورت دارد و آن هم به‌طور پیش‌فرض روی `127.0.0.1:8095` گوش می‌دهد.
اگر این پورت اشغال است، `APP_PORT` را در `.env` به یک پورت آزاد تغییر بده.

### ۱. اتصال VPS به GitHub

روی VPS، با کاربری که قرار است به‌روزرسانی را اجرا کند، ریپو را در یک پوشهٔ ثابت کلون کن.
برای ریپوی عمومی از HTTPS استفاده کن.

```sh
git clone https://github.com/mohammadpmf/instagram_aparat.git
cd instagram_aparat
```

برای ریپوی خصوصی، روی VPS یک کلید SSH اختصاصی بساز.

```sh
install -d -m 700 ~/.ssh
ssh-keygen -t ed25519 -f ~/.ssh/instagram_aparat_deploy -C instagram-aparat-vps
cat ~/.ssh/instagram_aparat_deploy.pub
```

کلید عمومی را در **Settings → Deploy keys → Add deploy key** گیت‌هاب اضافه کن و
گزینهٔ **Allow write access** را خاموش بگذار. هنگام اولین اتصال، اثرانگشت میزبان را با
[اثر‌انگشت‌های رسمی GitHub](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints) مقایسه کن.
سپس کلون کن و مسیر کلید را در تنظیمات محلی همان کلون ذخیره کن تا `git pull` هم از آن استفاده کند.

```sh
git -c core.sshCommand='ssh -i ~/.ssh/instagram_aparat_deploy -o IdentitiesOnly=yes' \
  clone git@github.com:mohammadpmf/instagram_aparat.git
cd instagram_aparat
git config --local core.sshCommand 'ssh -i ~/.ssh/instagram_aparat_deploy -o IdentitiesOnly=yes'
```

### ۲. تنظیم و اجرای اولیه

```sh
umask 077
cp .env.example .env
chmod 600 .env
openssl rand -hex 32
openssl rand -hex 32
```

در `.env` خروجی اول را برای `DJANGO_SECRET_KEY` و خروجی دوم را برای
`POSTGRES_DB_PASSWORD` بگذار. دامنهٔ واقعی API را در `DJANGO_ALLOWED_HOSTS` و نشانی
HTTPS آن را در `DJANGO_CSRF_TRUSTED_ORIGINS` بنویس. نام کاربر، نام دیتابیس و رمز آن هنگام
ساخت دیتابیس اعمال می‌شوند. تغییر رمز در `.env` به‌تنهایی رمز دیتابیس موجود را عوض نمی‌کند.

اگر VPS برای دریافت ایمیج‌ها از میرور چابکان استفاده می‌کند، این خط را به همان `.env`
اضافه کن. این تنظیم برای ایمیج PostgreSQL و ایمیج‌های پایهٔ Python و Nginx اعمال می‌شود.
[راهنمای میرور چابکان](https://mirror2.chabokan.net/registry/docker/)

```dotenv
DOCKER_IMAGE_PREFIX=mirror2.chabokan.net/library/
```

```sh
docker compose up -d --build --wait
docker compose ps
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py check --deploy
```

Django هنگام راه‌اندازی، مهاجرت‌های دیتابیس و `collectstatic` را اجرا می‌کند.
دیتابیس و تصاویر در volumeهای دائمی ذخیره می‌شوند. از هر دو بکاپ بگیر.
ارسال ایمیل در محیط عملیاتی غیرفعال است.

### ۳. وصل کردن دامنه به پراکسی VPS

رکورد DNS زیردامنه را به VPS اشاره بده و TLS را روی پراکسی فعلی فعال کن. اگر پراکسی
روی خود میزبان است، مقصد را `http://127.0.0.1:8095` قرار بده. پراکسی باید نام دامنهٔ
درخواست را در `Host` نگه دارد و خودش مقدار `X-Forwarded-Proto` را بر اساس اتصال
کاربر تنظیم کند. اگر پراکسی میزبان Nginx است، این تنظیم را در بخش `location` قرار بده.

```nginx
location / {
    client_max_body_size 25m;
    proxy_pass http://127.0.0.1:8095;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
}
```

اگر پراکسی خودش کانتینری است، فایل محلی `compose.override.yaml` را با نام شبکهٔ واقعی
پراکسی بساز و مقصد آن را `http://instagram-aparat-gateway:80` قرار بده. فقط سرویس
`gateway` را به شبکه‌ای وصل کن که پراکسی و سرویس‌های مورداعتماد روی آن هستند.

```yaml
services:
  gateway:
    networks:
      default: {}
      proxy:
        aliases:
          - instagram-aparat-gateway

networks:
  proxy:
    external: true
    name: existing_proxy_network
```

پس از تنظیم پراکسی، `https://api.example.com/instagram/posts/` و
`https://api.example.com/admin/` را با دامنهٔ واقعی امتحان کن.

### ۴. دریافت و اعمال به‌روزرسانی

پس از پوش کردن تغییرات روی شاخهٔ `main`، فرمان زیر را در همان پوشه روی VPS اجرا کن.

```sh
git pull --ff-only origin main && docker compose up -d --build --wait
```

این فرمان کد را از گیت‌هاب می‌گیرد و کانتینرهای لازم را با حفظ داده‌ها بازسازی می‌کند.
برای دیدن وضعیت از `docker compose ps` و برای بررسی خطا از
`docker compose logs --tail=100 web gateway` استفاده کن.

### بارگذاری دادهٔ نمونه

فیکسچرها ۱۰ پست و ۱۲ عکس نمونه دارند. حساب‌های نمونه امکان ورود و دسترسی مدیریتی ندارند.
برای بارگذاری اولیه، این دستورها را بعد از ساخت نسخه‌ای که عکس‌ها را دارد و قبل از ایجاد ادمین اجرا کن.
بررسی اول جلوی بارگذاری روی دیتابیسی را می‌گیرد که از قبل حساب یا محتوای پروژه دارد، چون فیکسچرها شناسهٔ ثابت دارند.

```sh
docker compose exec -T web python manage.py shell <<'PY'
from accounts.models import CustomUser
from instagram.models import Comment, Image, Post, UserProfile

if any(model.objects.exists() for model in (CustomUser, UserProfile, Post, Image, Comment)):
    raise SystemExit("Demo import stopped: the database already has users or content.")
PY
```

اگر بررسی با موفقیت تمام شد، تصاویر را در volume رسانه کپی کن و هر دو فیکسچر را یک‌جا بارگذاری کن.

```sh
docker compose exec -T web sh -ec '
  mkdir -p /app/media/images/demo
  cp -n /app/instagram/fixtures/post_images/*.jpg /app/media/images/demo/
' &&
docker compose exec -T web python manage.py loaddata accounts_data instagram_data
```

مسیر `/instagram/posts/1/` باید سه نشانی تصویر در فیلد `images` برگرداند.

### محدودیت انتشار و تأیید پست

هر حساب حداکثر پنج پست دارد و هر پست باید بین یک تا ده عکس داشته باشد.
پست‌های در انتظار و غیرفعال هم در سهمیه حساب می‌شوند. حذف پست یک جای خالی ایجاد می‌کند.
پست تازه یا پستی که کپشن یا عکس‌هایش تغییر کرده، تا تأیید در فهرست عمومی نمایش داده نمی‌شود.
صاحب پست می‌تواند وضعیت را در `GET /instagram/posts/mine/` ببیند.

برای انتشار، در پنل Django Admin بخش **Instagram → Posts** را باز کن، پست و تصاویرش را
بررسی کن، گزینهٔ **Is approved** را بزن و ذخیره کن. یک پست برای انتشار باید فعال نیز باشد.
مهاجرت پست‌های فعال قبلی را به‌عنوان پست‌های تأییدشده نگه می‌دارد.

### ثبت‌نام و ارسال پست از API

1. به `POST /api/register/` یک JSON با سه فیلد `username`، `phone_number` و
   `password` بفرست. شماره را با ارقام انگلیسی وارد کن. پاسخ `202` شامل
   `challenge_id` و `expires_in` است و ارسال پیامک به صف می‌رود.
2. به `POST /api/register/verify/` یک JSON با `challenge_id` و `otp` بفرست.
   کد را به‌صورت رشتهٔ شش‌رقمی وارد کن تا صفر ابتدایی حفظ شود. کد پنج دقیقه اعتبار دارد.
   کد صحیح در هر یک از سه تلاش حساب و پروفایل را می‌سازد و پاسخ `201` می‌دهد.
   دو خطای اول تعداد تلاش باقی‌مانده را برمی‌گردانند و خطای سوم کد را باطل می‌کند.
   درخواست کد جدید برای همان شماره پس از ۶۰ ثانیه ممکن است و کد قبلی را باطل می‌کند.
3. برای ورود، `username` و `password` را به `POST /api/token/` بفرست و توکن
   `access` را در Swagger با دکمهٔ **Authorize** وارد کن.
4. با `POST /instagram/posts/` پست را به‌صورت `multipart/form-data` بفرست.
   فیلد `images` یک تا ده عکس می‌گیرد و `caption` اختیاری است. پست پس از تأیید عمومی می‌شود.

#### تنظیم کاوه‌نگار روی VPS

در پنل کاوه‌نگار یک الگوی تأیید حاوی `%token` بساز و منتظر تأیید آن بمان.
کلید API و نام الگو را در `.env` سرور در `KAVENEGAR_API_KEY` و
`KAVENEGAR_OTP_TEMPLATE` بگذار. برای پیامک عادی، شمارهٔ خط ارسال را در
`KAVENEGAR_SENDER` تنظیم کن یا از خط پیش‌فرض پنل استفاده کن. شمارهٔ دریافت‌کنندهٔ
اعلان بررسی پست را در `POST_MODERATOR_PHONE_NUMBER` بگذار.
فعال بودن سرویس پیامک عادی و تأیید الگو را در پنل بررسی کن.

پس از بازسازی Compose، `docker compose logs --tail=100 worker` وضعیت کارگر را نشان
می‌دهد. پس از ثبت قطعی حساب، پیام خوش‌آمد و پس از ثبت قطعی پست تازه، پیام دارای شناسهٔ پست
وارد صف می‌شود. بدون تنظیم کلید و الگو، ثبت‌نام پاسخ `503` می‌دهد.

Redis حافظه‌ای، وضعیت موقت ثبت‌نام را بدون فایل ماندگار نگه می‌دارد.
با راه‌اندازی دوبارهٔ این Redis باید کد تازه گرفت. Redis جداگانهٔ Celery صف پیامک‌ها را
در volume نگه می‌دارد و پیام صف کد فقط شناسهٔ درخواست را دارد.
فهرست و جزئیات عمومی پست و پروفایل برای درخواست ناشناس تا ۶۰ ثانیه در حافظهٔ
هر پردازش Django می‌مانند. نسخهٔ مشترک کش و شمارنده‌های محدودیت نرخ درخواست
در جدول کش Django روی PostgreSQL نگهداری می‌شوند. بعد از ثبت تغییرات مرتبط،
نسخهٔ مشترک عوض می‌شود تا همهٔ پردازش‌ها از پاسخ قبلی عبور کنند.
جدول کش با مایگریشن ساخته می‌شود.
