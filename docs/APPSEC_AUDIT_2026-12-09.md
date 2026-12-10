# Auditoría AppSec de OverRoll

Fecha: 9 de diciembre de 2026, America/Mexico_City. Comprobaciones ejecutadas durante la madrugada UTC del 10 de diciembre. Repositorio: `SHAGGOS2/OverRoll`, rama `web-version`. Base revisada: `430707d69aea37aa0c2f94f59135ecb5b17e2da8`, más las correcciones incluidas junto a este informe.

## Resultado y alcance

No se confirmó una vulnerabilidad crítica explotable en la web pública. Se encontró una dependencia de desarrollo con avisos de severidad alta y problemas de validación y exposición de errores en el programa de escritorio. Las correcciones de código están aplicadas en esta revisión; no son ejemplos pendientes de integrar.

La web es una SPA estática React/Vite, con preferencias y perfiles en el navegador. No tiene servidor de aplicación, cuentas, base de datos, pagos, cupones, asistente de IA ni subida de archivos. El repositorio también conserva una aplicación Python/QML: su pequeño servicio HTTP solo escucha en `127.0.0.1`, utiliza un puerto asignado por el sistema y exige un token aleatorio por instancia. Ese servicio **no se despliega en Cloudflare Pages**.

Se revisaron fuentes web y Python/QML, herramientas de actualización, dependencias, configuración de compilación, recursos públicos, código de exportación de imágenes, almacenamiento local e historial Git disponible. Se hicieron solicitudes de lectura limitadas al dominio autorizado; no se ejecutaron ataques de carga, extracción de datos ni pruebas contra servidores de los juegos.

Los estados de los 14 puntos describen el resultado después de corregir el código. `[NO APLICA]` significa que esa función no existe en esta arquitectura, no que se haya certificado un backend inexistente. `[SEGURO]` se limita al control concreto comprobado y al alcance disponible.

**Infraestructura revisada:** después del acceso autorizado a Cloudflare se inspeccionó la zona real. El CNAME raíz está proxied hacia `overroll.pages.dev` y no tiene un Worker conectado. Se verificaron el certificado, WAF gratuito, mitigación DDoS y reglas; se aplicaron Full (strict), TLS mínimo 1.2, una regla de tasa y un bloqueo de sondeos a archivos sensibles. La configuración observada y sus comprobaciones HTTP se registran en `docs/cloudflare-security.json`. No se inspeccionaron valores privados de secretos de despliegue ni se certificaron todos los permisos IAM de la cuenta. Las cabeceras de `web/public/_headers` se aplican a respuestas estáticas de Pages; no protegerían automáticamente futuras Pages Functions.

## Inventario de superficies

| Superficie | Datos / autoridad | Control comprobado |
| --- | --- | --- |
| Web pública | Catálogos, retratos, audio y código estáticos | CSP, rutas de recursos locales, validación de JSON y límites de lectura |
| Perfiles y escuadras web | Preferencias del mismo navegador | Normalización de tipos, nombres como texto React, límites de colecciones |
| Ruleta y PNG | Cálculos y renderizado local | Límites numéricos, aleatoriedad criptográfica de ruleta, imágenes del mismo origen, salida PNG |
| Escritorio `/state` | Un archivo local de configuración | Token, Host/Origin, JSON acotado y escritura atómica |
| Escritorio `/overfast/players…` | Estadísticas públicas externas | Token, destino HTTPS fijo, rutas limitadas, redirecciones restringidas y tamaño máximo |
| Administración, cuentas, comercio, BD y LLM | No implementados | No existe endpoint ni política de BD que evaluar |

## 1. Rutas administrativas expuestas

**Estado:** [NO APLICA]

**Ubicación exacta:** `web/src/main.tsx:52–60`; `web/src/App.tsx:796` (SPA); `web/package.json:6–25`; `source/owrp/local_helper.py:105–154` (único servicio HTTP propio).

**Riesgo en OverRoll:** No hay `/admin`, `/dashboard`, API administrativa, cuentas ni roles de servidor. Las consultas de lectura a `/admin` y `/dashboard` devolvieron el shell HTML de la SPA, no un panel ni datos administrativos. Un HTTP 200 del fallback de Pages no demuestra acceso administrativo. El helper de escritorio ya tenía autenticación por token; se endurece también Host/Origin.

**Solución exacta:** No corresponde añadir un login cosmético a una web local. Para el servicio que sí existe, cada ruta de datos valida en el servidor antes de leer o escribir. Se conserva el token impredecible; no se usa una bandera del frontend como autorización.

`source/owrp/local_helper.py:66–86`

```python
            def _trusted_request(self) -> bool:
                try:
                    parsed = urlsplit(self.path)
                except ValueError:
                    return False
                return (
                    len(self.headers.get_all("Host", [])) == 1
                    and self.headers.get("Host") == urlsplit(owner.root).netloc
                    and len(self.headers.get_all("Origin", [])) <= 1
                    and self.headers.get("Origin") in (None, "null", owner.root)
                    and not parsed.scheme and not parsed.netloc
                )

            def _authorized(self) -> bool:
                supplied = self.headers.get("X-OverRoll-Token", "")
                return (
                    self._trusted_request()
                    and len(self.headers.get_all("X-OverRoll-Token", [])) == 1
                    and bool(supplied)
                    and hmac.compare_digest(supplied.encode("utf-8"), owner.token.encode("ascii"))
                )
```


## 2. IDOR

**Estado:** [NO APLICA]

**Ubicación exacta:** `web/src/App.tsx:505–528` y `:805–811` (perfiles locales); `source/owrp/local_helper.py:107–121` (estado y proxy).

**Riesgo en OverRoll:** Los IDs de perfiles seleccionan preferencias del mismo navegador. No identifican recursos privados de otros usuarios ni activan peticiones autenticadas a un backend. El parámetro de jugador del proxy de escritorio solicita estadísticas públicas; la sesión local sigue siendo obligatoria. No existe `/users/:id` ni un repositorio multiusuario que permita leer objetos ajenos.

**Solución exacta:** No hay consulta de propietario que corregir. Se mantienen los IDs dentro de las estructuras locales normalizadas y se exige autorización del helper antes de cualquier ruta. Si en el futuro hay cuentas o sincronización, la comprobación de propietario debe incorporarse al nuevo backend antes de habilitarlo.

## 3. Secretos y API keys expuestas

**Estado:** [SEGURO]

**Ubicación exacta:** `web/vite.config.ts:1–8`; `web/src/App.tsx:797` (`BASE_URL`); `.gitignore:1–10`; `source/owrp/local_helper.py:40–45`; `web/dist/assets/` (artefactos generados, no versionados).

**Riesgo en OverRoll:** No se hallaron claves privadas mediante patrones de tokens GitHub/AWS/Google/Stripe/OpenAI, JWT, URI con credenciales, claves PEM y asignaciones de secretos. Se revisaron 85 commits y 464 blobs de texto históricos, además de fuentes y artefactos compilados. `BASE_URL` es una ruta pública. El identificador de Cloudflare Web Analytics no concede permisos de administración. El token del helper se genera en memoria y no forma parte del bundle. Un escaneo por patrones no verifica secretos fuera del repositorio ni sustituye el escaneo del proveedor.

**Solución exacta:** Se evita versionar archivos de entorno y claves; el servidor local mantiene un token aleatorio de 32 bytes y comparación constante. No se necesita rotar una clave que no fue encontrada.

`.gitignore:1–10`

```gitignore
.env
.env.*
!.env.example
*.pem
*.key
node_modules/
web/dist/
__pycache__/
*.py[cod]
.venv/
```
`source/owrp/local_helper.py:40–45`

```python
    def __init__(self, user_root: Path) -> None:
        self.state_path = user_root / "data" / "qml_state.json"
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._state_lock = threading.Lock()
        self.token = secrets.token_urlsafe(32)
```


## 4. Manipulación de precios y parámetros comerciales

**Estado:** [NO APLICA]

**Ubicación exacta:** `web/package.json:13–25`; `web/src/App.tsx:796–859`; `source/owrp/local_helper.py:107–154`.

**Riesgo en OverRoll:** OverRoll no vende productos, no calcula importes, no tiene carrito, impuestos, planes comerciales ni API de cobro. Cambiar una probabilidad de la ruleta modifica una preferencia local, no un precio ni saldo.

**Solución exacta:** No existe código comercial que corregir. No se añade una base de datos o una pasarela a una herramienta que debe seguir siendo local.

## 5. Cantidades y límites numéricos

**Estado:** [SEGURO]

**Ubicación exacta:** `web/src/rouletteModel.ts:2–26`; `web/src/catalogSecurity.ts:1–117`; `web/src/App.tsx:398–441,505–528,642–650`; `web/src/RosterModule.tsx:384–405`; `web/src/imageExport.ts:2–4,48–62`; `source/owrp/profile_validation.py:10–66`; `source/owrp/local_helper.py:130–154,176–206`.

**Riesgo en OverRoll:** Antes de la corrección, un JSON de perfiles de escritorio con `games.overwatch.heroes = null` o con un bucket numérico podía provocar una excepción al importarlo o cargarlo. Colecciones y respuestas sin un límite de lectura consistente podían consumir memoria o bloquear la interfaz. Esto requiere que el usuario abra/modifique datos locales, o recibir datos inválidos de un recurso cargado; no permite transferencias negativas ni fraude, porque no hay saldos.

**Solución exacta:** Se limita cada catálogo a 4 MB reales leídos del stream; se validan MIME, UTF-8, objetos, listas, IDs y rutas. Se limitan perfiles web a 100, cada bucket a 256 claves, nombres e IDs; el estado local se lee hasta 2 MB de caracteres. El escritorio admite archivos de perfiles de hasta 5 MB, 100 filas, y comprueba los tipos anidados. `/state` admite de 1 a 2.000.000 bytes, JSON objeto y números finitos. Los pesos de ruleta quedan entre 1 y 64; los tickets exigen enteros seguros positivos. No hay esquema SQL que modificar.

`web/src/catalogSecurity.ts:37–62`

```typescript
export async function readCatalogJson(response: Response): Promise<unknown> {
  if (!response.ok || !/^application\/(?:[a-z0-9.+-]*\+)?json(?:\s*;|$)/i.test(response.headers.get('content-type') ?? '')) throw new Error('Catalog response unavailable')
  if (Number(response.headers.get('content-length')) > MAX_CATALOG_BYTES) {
    await response.body?.cancel()
    throw new Error('Catalog too large')
  }
  const reader = response.body?.getReader()
  if (!reader) throw new Error('Catalog body unavailable')
  const decoder = new TextDecoder('utf-8', { fatal: true })
  let bytes = 0, source = ''
  try {
    for (;;) {
      const chunk = await reader.read()
      if (chunk.done) break
      bytes += chunk.value.byteLength
      if (bytes > MAX_CATALOG_BYTES) {
        await reader.cancel()
        throw new Error('Catalog too large')
      }
      source += decoder.decode(chunk.value, { stream: true })
    }
    source += decoder.decode()
    return JSON.parse(source) as unknown
  } finally { reader.releaseLock() }
}

```
`web/src/App.tsx:505–528`

```typescript
function normalizeProfiles(raw: unknown): UserProfile[] {
  if (!Array.isArray(raw)) return []
  const ids = new Set<string>()
  const bucket = (value: unknown) => Array.isArray(value) ? [...new Set(value.slice(0, 256).filter((key): key is string => typeof key === 'string' && /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(key) && key.length <= 100))] : []
  return raw.slice(0, 100).flatMap((item, index) => {
    if (!item || typeof item !== 'object' || Array.isArray(item)) return []
    const source = item as Partial<UserProfile>
    const heroes = source.heroes && typeof source.heroes === 'object' ? source.heroes : emptyProfileHeroes()
    let id = typeof source.id === 'string' && /^[a-zA-Z0-9_.-]{1,80}$/.test(source.id) && !['__proto__', 'constructor', 'prototype'].includes(source.id) ? source.id : `profile-recovered-${index}`
    let collision = 0
    while (ids.has(id)) id = `profile-recovered-${index}-${++collision}`
    ids.add(id)
    return [{
      id,
      name: sanitizePersonName(source.name, PROFILE_NAME_MAX_LENGTH) || `Perfil${index + 1}`,
      heroes: {
        main: bucket(heroes.main),
        played: bucket(heroes.played),
        practice: bucket(heroes.practice),
        avoid: bucket(heroes.avoid),
      },
    }]
  })
}
```
`source/owrp/profile_validation.py:20–38`

```python
def clean_keys(value: object, limit: int = 512) -> list[str]:
    if not isinstance(value, list):
        return []
    return sorted({key for key in value[:limit] if isinstance(key, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,100}", key)})


def read_profile_file(path: Path) -> dict:
    def reject_constant(_value: str) -> None:
        raise ValueError("Invalid JSON number")

    try:
        with path.open("rb") as stream:
            body = stream.read(MAX_PROFILE_BYTES + 1)
        if len(body) > MAX_PROFILE_BYTES:
            return {}
        payload = json.loads(body.decode("utf-8"), parse_constant=reject_constant)
        return payload if isinstance(payload, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}
```
`web/src/rouletteModel.ts:1–5`

```typescript
export type WeightedItem = { key: string; weight: number }
export function normalizeWeight(value: unknown): number {
  const number = Number(value)
  return Number.isFinite(number) ? Math.max(1, Math.min(64, Math.round(number))) : 1
}
```


## 6. Bypass de pagos y webhooks

**Estado:** [NO APLICA]

**Ubicación exacta:** `web/package.json:13–25`; `web/src/main.tsx:52–60`; `source/owrp/local_helper.py:107–154`.

**Riesgo en OverRoll:** No existe integración con Stripe, PayPal u otra pasarela; tampoco estado “pagado”, webhook o callback de compra. Los parámetros de URL no confirman ninguna operación comercial.

**Solución exacta:** No hay webhook que firmar ni estado de pago que proteger. Si se incorpora comercio, esa funcionalidad necesitará su propio diseño de servidor y verificación criptográfica del proveedor.

## 7. Cupones, descuentos y condiciones de carrera

**Estado:** [NO APLICA]

**Ubicación exacta:** `web/package.json:13–25`; `source/owrp/local_helper.py:189–206` (escritura de estado local, no canje).

**Riesgo en OverRoll:** No hay cupones ni descuentos. Sí se detectó un riesgo independiente de integridad en el helper: dos escrituras podían competir por el mismo archivo temporal. No permite obtener dinero o privilegios, pero podía perder una actualización o fallar al guardar preferencias.

**Solución exacta:** No se inventa una transacción de BD. La escritura local se serializa con un lock, utiliza un temporal de nombre único en el mismo directorio y termina con un reemplazo atómico. Dos instancias tampoco comparten el nombre temporal; prevalece el último guardado completo.

`source/owrp/local_helper.py:189–203`

```python
    def _write_state(self, payload: dict[str, object]) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
        if len(body) > MAX_REQUEST_BYTES:
            raise ValueError("State too large")
        with self._state_lock:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(mode="wb", dir=self.state_path.parent, prefix=".qml-state-", delete=False) as stream:
                    temporary = Path(stream.name)
                    stream.write(body)
                temporary.replace(self.state_path)
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
```


## 8. Escalada de privilegios / Mass Assignment

**Estado:** [NO APLICA]

**Ubicación exacta:** `web/src/App.tsx:505–528`; `web/src/RosterModule.tsx:384–405`; `source/owrp/profile_validation.py:41–66`; `source/owrp/controller.py:933–963,2268–2290`.

**Riesgo en OverRoll:** No hay registro, usuarios de servidor ni campos con autoridad como `isAdmin`, `credits` o `plan`. Los perfiles son reglas locales de selección. Inyectar `role:"admin"` en un perfil no crea permisos. Aun así, se reconstruyen estructuras conocidas y se descartan campos ajenos en vez de propagar el JSON completo.

**Solución exacta:** Las normalizaciones web y de escritorio copian exclusivamente ID, nombre, buckets y configuración permitida por juego. Los roles del catálogo Overwatch solo admiten tank/damage/support.

`source/owrp/profile_validation.py:56–65`

```python
        games = raw.get("games") if isinstance(raw.get("games"), dict) else {}
        overwatch = games.get("overwatch") if isinstance(games.get("overwatch"), dict) else {}
        groups = raw.get("heroes") if isinstance(raw.get("heroes"), dict) else overwatch.get("heroes", {})
        groups = groups if isinstance(groups, dict) else {}
        result.append({
            "id": profile_id,
            "name": clean_name(raw.get("name"), fallback_name),
            "heroes": {bucket: clean_keys(groups.get(bucket), 256) for bucket in PROFILE_BUCKETS},
            "games": games,
        })
```

El campo `games` de esas filas se normaliza de nuevo mediante `_normalize_profile_games` en `controller.py:2282`; no se persiste el objeto importado sin ese paso.

## 9. Fuerza bruta de códigos, OTP y login

**Estado:** [NO APLICA]

**Ubicación exacta:** `source/owrp/local_helper.py:18–19,45,79–86`; `web/src/rouletteModel.ts:15–20`; `web/public/_headers:2`.

**Riesgo en OverRoll:** No hay login, OTP, PIN de acceso o recuperación de cuentas en la web. Los códigos de temas del escritorio son cosméticos; no autorizan acceso. El helper usa 32 bytes aleatorios por instancia y no está expuesto en Internet. No corresponde añadir un bloqueo de cuentas inexistentes. Los límites de tráfico son una capa distinta: se activó en Cloudflare una regla de 30 solicitudes a `/` por IP cada 10 segundos, con bloqueo de 10 segundos y exclusión de bots verificados. No sustituye un límite de intentos de login si se añade autenticación en el futuro.

**Solución exacta:** Se mantiene `secrets.token_urlsafe(32)` con `hmac.compare_digest` y rechazo de Host/Origin inesperados. No se sustituyen por códigos cortos o valores predecibles. La regla de tráfico público figura al final y está aplicada; no incluye imágenes, audio ni catálogos y no se ha sometido a una prueba de carga del umbral.

## 10. Prompt Injection

**Estado:** [NO APLICA]

**Ubicación exacta:** `web/package.json:13–25`; `requirements.txt:1`; `source/owrp/local_helper.py:206–222`; `web/src/useOverwatchText.ts:7–19`.

**Riesgo en OverRoll:** El proyecto fue asistido con IA durante el desarrollo, pero la aplicación no ejecuta un LLM, agente, chat, RAG ni tool calling. Los textos de personajes son archivos JSON y se muestran como texto; no se convierten en instrucciones para un modelo.

**Solución exacta:** No existe prompt ni herramienta de IA que corregir. Se validan los datos de catálogos como datos. No se añade un modelo ni un servicio externo.

## 11. XSS almacenado y reflejado

**Estado:** [SEGURO]

**Ubicación exacta:** `web/src/personName.ts:1–13`; `web/src/App.tsx:519,1729–1740,2137–2145`; `web/src/overwatchText.ts:16–24`; `web/src/catalogSecurity.ts:10–31`; `web/public/_headers:2`; `source/qml/ProfilesPage.qml:59,189,462`; `source/qml/GameRosterPage.qml:339`; `source/qml/Main.qml:298`; `source/owrp/profile_validation.py:14–17`.

**Riesgo en OverRoll:** En el frontend no se encontró un flujo de texto del usuario hacia `innerHTML`, `dangerouslySetInnerHTML`, `v-html`, `document.write` o evaluación dinámica. React interpola los nombres como texto, y las exportaciones usan Canvas. En QML sí existía una diferencia relevante: `Text` usa detección automática de formato; un nombre importado podía interpretarse como rich text e intentar cargar imágenes externas. Esto es inyección de contenido Qt, no una ejecución JavaScript/RCE demostrada en la web.

**Solución exacta:** Los nombres web siguen admitiendo letras Unicode, dígitos y espacios, sin símbolos, y se renderizan mediante React. Se valida el contenido localizado y se restringen los recursos a rutas locales. En las pantallas QML que muestran nombres se fija explícitamente `Text.PlainText`; también se normalizan los nombres importados. La CSP no permite scripts inline, eval, objetos ni marcos; el inline CSS se conserva porque el diseño de React utiliza estilos dinámicos. La CSP complementa el renderizado seguro, no lo sustituye.

`web/src/personName.ts:1–13`

```typescript
export const PLAYER_NAME_MAX_LENGTH = 22
export const PROFILE_NAME_MAX_LENGTH = 28
export const PERSON_NAME_PATTERN = '[\\p{L}\\p{Nd} ]*'
export const PERSON_NAME_HINT = 'Solo letras, números y espacios. Sin símbolos.'

// This is an input policy, not HTML escaping. Render names as React text or
// canvas text; never interpolate them into HTML, scripts, URLs, or CSS.
export function sanitizePersonName(value: unknown, maxLength = PLAYER_NAME_MAX_LENGTH): string {
  if (typeof value !== 'string') return ''
  // Keep a trailing space so controlled inputs can start the next word.
  const lettersAndDigits = value.normalize('NFC').replace(/[^\p{L}\p{Nd} ]/gu, '').replace(/ +/gu, ' ').replace(/^ /u, '')
  return Array.from(lettersAndDigits).slice(0, maxLength).join('')
}
```
`source/owrp/profile_validation.py:14–17`

```python
def clean_name(value: object, fallback: str = "") -> str:
    source = unicodedata.normalize("NFC", value[:512]) if isinstance(value, str) else ""
    source = "".join(char for char in source if char.isalnum() or char == " " or unicodedata.category(char).startswith("M"))
    return " ".join(source.split())[:64].strip() or fallback
```

Ejemplo aplicado en las etiquetas de perfiles:

```qml
Text {
    textFormat: Text.PlainText
    text: appController.currentProfileName || ui.no_profile
}
```

El archivo real conserva las propiedades visuales originales junto a `textFormat`. Se aplicó a Main, ProfilesPage, GameRosterPage, PlayerRow, ModulePlayerRow y OverlayHeroCard.

## 12. Subida arbitraria de archivos

**Estado:** [NO APLICA]

**Ubicación exacta:** `web/src/imageExport.ts:1–78`; `web/src/teamImage.ts:36–58`; `source/owrp/controller.py:2268–2301`; `source/owrp/profile_validation.py:26–38`.

**Riesgo en OverRoll:** No hay endpoint multipart, formulario de upload, almacenamiento de archivos de visitantes ni directorio ejecutable de subidas. Exportar un PNG mediante Canvas no es una subida. La importación de escritorio abre un JSON local elegido por el usuario y no ejecuta sus contenidos. Las imágenes incluidas en el repositorio son recursos curados, no archivos aportados por visitantes.

**Solución exacta:** No corresponde crear un endpoint de subida para aplicar controles a una función inexistente. Se conserva la exportación como PNG rasterizado, URL de imagen del mismo origen bajo `/assets/`, timeout, límite de píxeles y tamaño, nombre saneado y revocación del blob. La importación JSON local sí recibe validación y límites, descritos en el punto 5.

`web/src/imageExport.ts:6–16`

```typescript
export function safeAssetUrl(path: unknown, base = '/', origin = window.location.origin): string {
  if (typeof path !== 'string' || !path || (/[\\]/u.test(path) || Array.from(path).some((char) => char.codePointAt(0)! <= 32)) || path.startsWith('//')) return ''
  try {
    const root = new URL(base, origin)
    const url = new URL(path, root)
    if (url.origin !== origin || !/^https?:$/.test(url.protocol) || url.username || url.password || url.search || url.hash) return ''
    if (!url.pathname.startsWith(`${root.pathname.replace(/\/$/, '')}/assets/`)) return ''
    if (!/\.(?:png|jpe?g|webp|svg|gif)$/i.test(url.pathname)) return ''
    return url.href
  } catch { return '' }
}
```
`web/src/imageExport.ts:47–59`

```typescript
export function canvasToPng(canvas: HTMLCanvasElement): Promise<Blob> {
  if (!(canvas.width > 0 && canvas.height > 0) || canvas.width * canvas.height > MAX_EXPORT_PIXELS) return Promise.reject(new Error('Tamaño de exportación no permitido'))
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('No se pudo terminar la imagen')), 15000)
    try {
      canvas.toBlob((blob) => {
        clearTimeout(timer)
        if (!blob || blob.type !== 'image/png' || !blob.size || blob.size > 32_000_000) reject(new Error('PNG no válido'))
        else resolve(blob)
      }, 'image/png')
    } catch (error) { clearTimeout(timer); reject(error) }
  })
}
```


## 13. Inyección SQL / NoSQL y políticas de BD

**Estado:** [NO APLICA]

**Ubicación exacta:** `web/package.json:13–25`; `requirements.txt:1`; `source/owrp/local_helper.py:176–206`; `source/owrp/controller.py:968–995`.

**Riesgo en OverRoll:** No hay motor SQL/NoSQL, ORM, cliente Supabase/Firebase, credenciales de BD, migraciones SQL ni políticas RLS en el repositorio. Los perfiles se serializan como JSON local. Una cadena con comillas no se concatena en una consulta porque no existe una consulta a BD.

**Solución exacta:** No se puede declarar “RLS activado” ni proporcionar una política ficticia. No hay SQL que parametrizar. Se mantiene la deserialización JSON con validación de estructura y escritura local acotada; si se incorpora BD deberá auditarse esa nueva superficie.

## 14. Configuración general y exposición de información

**Estado:** [PARCIAL / RIESGO MEDIO]

**Ubicación exacta:** `web/public/_headers:1–9`; `web/vite.config.ts:1–8`; `web/package.json:25` y lockfile; `web/src/main.tsx:12–45`; `web/src/RosterModule.tsx:513–573`; `source/owrp/local_helper.py:55–103,130–154,206–222`; `.gitignore:1–10`; `docs/cloudflare-security.json:1–50` (configuración observada en el panel).

**Riesgo en OverRoll:** La dependencia Vite 8.2.0 tenía avisos de severidad alta asociados al servidor de desarrollo, entre ellos GHSA-587h-7wmj-h5pm. El sitio se publica como archivos estáticos, por lo que no se demostró ese vector contra el servidor de producción. El helper devolvía `str(exc)`, que podía revelar rutas locales o detalles del proveedor. Faltaban algunas restricciones explícitas de CSP y aislamiento entre orígenes. La zona aceptaba TLS 1.0 y usaba modo Full, que cifra sin validar el certificado del origen. Esto amplía las opciones de protocolo y reduce la verificación de identidad del origen; no se demostró una intercepción activa. No había reglas personalizadas ni rate limiting. El WAF gratuito ya estaba activo automáticamente. Los permisos IAM y secretos privados del despliegue no se deducen del repositorio ni quedaron certificados por esta revisión. No hay cookies de sesión de aplicación que marcar HttpOnly; cookies que agregue Cloudflare dependen de sus funciones y configuración.

**Solución exacta:** Vite actualizado a 8.4.2 con lockfile; auditoría npm sin avisos conocidos. Se elimina el fallback remoto obsoleto de Doctrine: el navegador carga catálogos locales y la CSP permite conexiones solo al mismo origen. Se añaden restricciones de base, formularios, marcos, workers, COOP y CORP, conservando la ruta concreta del beacon de Cloudflare que ya usaba el sitio. El helper exige Host/Origin y token, devuelve errores genéricos, no identifica la versión de Python y restringe redirecciones al proveedor HTTPS y rutas de jugadores. No se habilita CORS `*` con credenciales. El CORS `null` del helper se conserva por el origen opaco de QML y siempre requiere token para datos.

`web/public/_headers:1–9`

```text
/*
  Content-Security-Policy: default-src 'none'; script-src 'self' https://static.cloudflareinsights.com/beacon.min.js https://static.cloudflareinsights.com/beacon.min.js/; script-src-attr 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; media-src 'self'; connect-src 'self'; manifest-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-src 'none'; frame-ancestors 'none'; worker-src 'none'; upgrade-insecure-requests
  X-Content-Type-Options: nosniff
  X-Frame-Options: DENY
  Strict-Transport-Security: max-age=31536000
  Referrer-Policy: strict-origin-when-cross-origin
  Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=(), usb=()
  Cross-Origin-Opener-Policy: same-origin
  Cross-Origin-Resource-Policy: same-origin
```
`source/owrp/local_helper.py:146–154`

```python
                        raise ValueError("State must be an object")
                    owner._write_state(payload)
                except (ValueError, RecursionError):
                    self._send(400, {"error": "Invalid JSON state"})
                    return
                except OSError:
                    self._send(500, {"error": "Unable to save state"})
                    return
                self._send(200, payload)
```

Dependencia corregida en `web/package.json:25`:

```json
"vite": "^8.4.2"
```

El lockfile forma parte de la corrección; instalar mediante `npm ci`, no editando solo esa línea.

En Cloudflare se aplicaron estos ajustes del dominio (estado observado, no credenciales):

```json
{
  "ssl": "strict",
  "min_tls_version": "1.2",
  "always_use_https": "on",
  "tls_1_3": "on"
}
```

`always_use_https` y `tls_1_3` ya estaban activos; se conservaron. Se añadieron estas reglas mediante el editor de expresiones, ambas con estado **Active**:

```text
Regla: OverRoll: navegación repetitiva
Expresión: (http.request.uri.path eq "/" and not cf.client.bot)
Contador: IP
Umbral: 30 solicitudes / 10 segundos
Acción: Block
Duración: 10 segundos

Regla: OverRoll: archivos sensibles
Expresión: (starts_with(lower(http.request.uri.path), "/.git") or starts_with(lower(http.request.uri.path), "/.env") or starts_with(lower(http.request.uri.path), "/.svn") or starts_with(lower(http.request.uri.path), "/.hg"))
Acción: Block
```

Las ubicaciones operativas son SSL/TLS → Overview y Edge Certificates; Security → Security rules y Settings → Web application exploits. Los valores completos, expresiones y comprobaciones se conservan en `docs/cloudflare-security.json`. El estado parcial de este punto corresponde a la cobertura pendiente de IAM/secretos privados del proveedor y al despliegue Workers separado que falla; no significa que esas dos reglas o TLS sigan pendientes. No se ha confirmado una vulnerabilidad de esos permisos ni una exposición de secretos.

## Correcciones priorizadas

No se confirmó un hallazgo crítico. La prioridad refleja el riesgo comprobado, no el orden de los 14 ejemplos del video.

| Prioridad | Severidad / alcance | Corrección y estado |
| --- | --- | --- |
| 1 | Alta, desarrollo | **Aplicada:** Vite 8.2.0 → 8.4.2 y lockfile. El dev server no debe utilizarse como servidor público de producción. |
| 2 | Media, transporte público | **Aplicada:** modo Full → Full (strict), validación del certificado del origen; TLS mínimo 1.0 → 1.2. HTTPS y TLS 1.3 verificados activos. |
| 3 | Media, escritorio / archivo abierto por el usuario | **Aplicada:** perfiles JSON con tipos anidados inválidos o colecciones sin límites. Lectura y normalización centralizadas, IDs únicos y límites de tamaño. |
| 4 | Media, escritorio | **Aplicada:** nombres como `Text.PlainText` y errores genéricos sin rutas locales o detalles del proveedor. |
| 5 | Baja / defensa adicional, web | **Aplicada:** JSON acotado por bytes reales, MIME/UTF-8/esquema, IDs y rutas locales; timeouts, cancelación y límites de almacenamiento. |
| 6 | Baja / defensa adicional, perímetro | **Aplicada:** rate limiting solo para `/`; bloqueo de sondeos a `.env`, `.git`, `.svn` y `.hg`. WAF gratuito y DDoS verificados activos. |
| 7 | Baja / defensa adicional, navegador y helper | **Aplicada:** CSP más estricta, COOP/CORP, Host/Origin, redirecciones controladas, token constante y temporales únicos con reemplazo atómico. |
| 8 | Preventiva, repositorio | **Aplicada:** exclusión de entornos y claves, escaneo de secretos y revisión de artefactos. |

Pendiente operativo: el check independiente `Workers Builds: overroll` falla, aunque no hay Worker conectado al dominio y Pages publica correctamente. No se deshabilitó ni eliminó ese recurso sin investigar su uso histórico. La revisión de IAM de la cuenta y de valores privados de secretos de despliegue queda fuera de lo certificado; no se solicita compartirlos por chat.

## Cloudflare: configuración aplicada y comprobada

| Control | Antes / observado | Estado final |
| --- | --- | --- |
| DNS del dominio | CNAME proxied a `overroll.pages.dev`; sin Worker conectado | Conservado, verificado |
| Certificado de borde | Universal activo, gestionado por Cloudflare | Conservado |
| Cifrado al origen | Full, automático | **Full (strict)** |
| TLS mínimo | 1.0 | **1.2**, comprobado tras recargar el panel |
| Redirección HTTPS | Activa | Conservada |
| TLS 1.3 | Activo | Conservado |
| WAF | Cloudflare Managed Free Ruleset, 48 reglas, siempre activo | Verificado; no se adquirió un plan de pago |
| DDoS | Protecciones de red y SSL/TLS activas; HTTP siempre habilitado | Verificado, sin overrides |
| Tasa de navegación | Sin reglas | **30 solicitudes / 10 segundos / IP** a `/`, bloqueo de 10 segundos, bots verificados excluidos |
| Sondeos de archivos | Sin reglas personalizadas; fallback HTML | **Block** para prefijos `.env`, `.git`, `.svn`, `.hg` en la raíz |

Las dos reglas se guardaron y se observaron **Active** en el panel. Solicitudes de lectura posteriores obtuvieron 403 para `/.env`, `/.git/config`, `/.svn/entries` y `/.hg/hgrc`; `/`, el catálogo y el retrato de Hudson conservaron HTTP 200. El navegador volvió a cargar la web y generó un equipo, incluido Hudson con ventajas en español, sin errores de aplicación o CSP observados.

El límite solo evalúa la página raíz y no pretende cubrir todas las rutas posibles del fallback SPA ni todo ataque distribuido. Se eligió ese alcance para no limitar las precargas de imágenes, audio y JSON. Conviene revisar eventos y ajustar el umbral si aparecen falsos positivos por IPs compartidas. No se ejecutó una prueba de carga ni se provocó intencionadamente el umbral de bloqueo.

Las expresiones del bloqueo no sustituyen excluir secretos del artefacto ni controles de autorización si se añade un backend. No se modificaron DNS de correo, países permitidos, permisos de aplicaciones, credenciales o suscripciones de pago.

## Verificación realizada

- `npm test`: **112 pruebas aprobadas**. Incluye catálogos reales, imágenes existentes, referencias de Team-Ups, límites, JSON malformado, MIME incorrecto, UTF-8 inválido, Content-Length falso, nombres, exportación PNG, ruleta y persistencia.
- `python -m unittest discover -s tests -p test_appsec.py -v`: **8 pruebas aprobadas**. Solicitudes HTTP reales al helper en loopback, token ausente/incorrecto, Host/Origin ajenos, MIME, números no finitos, límites, errores genéricos, escrituras concurrentes, rutas y redirecciones; perfiles malformados y etiquetas QML como texto.
- `npm run build`: compilación TypeScript/Vite correcta. Aviso de rendimiento por chunk JS superior a 500 kB; no es un hallazgo de seguridad.
- `npm run lint`: sin errores; 10 advertencias de hooks/Fast Refresh/variable de prueba, documentadas y sin atribuirles una vulnerabilidad no demostrada.
- `npm audit --json`: **0 avisos conocidos**, incluyendo dependencias de desarrollo, a la fecha de la consulta. No es garantía de ausencia de vulnerabilidades nuevas.
- Consulta OSV para la dependencia directa `PySide6==6.11.1`: sin advisories devueltos. No se instaló ni ejecutó la interfaz Qt completa en este entorno; sus pruebas de integración previas que requieren PySide6 no se afirman aprobadas. El test nuevo usa stdlib.
- Escaneo de secretos por patrones sobre fuentes, historial disponible (85 commits / 464 blobs de texto) y bundle compilado: sin coincidencias. No evalúa secretos de la cuenta de despliegue ni elimina la necesidad de protección de secretos en GitHub.
- 22 SVG públicos revisados: sin scripts, foreignObject, manejadores inline o referencias activas externas de los patrones buscados. Build sin `.map`, `.env`, claves privadas, PHP o fuentes Python publicados.
- Lectura inicial de `/admin`, `/dashboard`, `/api/users/1`, `/.env`, `/.git/config` y un `.map` inexistente: shell HTML de la SPA, sin secretos ni endpoints. Después de la regla de Cloudflare, las rutas sensibles `.env` y `.git` devuelven 403. El fallback 200 de otras rutas no demuestra un panel administrativo.
- Prueba visual en navegador: Hudson aparece en ruleta y se genera como Daño/Especialista; ventajas cambian entre inglés y español sin quedar fijadas al idioma del catálogo base. Comprobación posterior al despliegue `5565b0df9b1cae1d49cc26f51e67d396b02d39f6`: CSP, HSTS, nosniff, COOP y CORP entregados por el dominio; JS `index-D3Oukm9-.js` y CSS `index-CUpzgE7X.css` corresponden al build revisado. Los 31 archivos públicos modificados y los dos bundles se compararon byte a byte con el build local. En navegador, Hudson, Nightcrawler y Hush aparecen con sus roles; se generan equipos y se muestran ventajas en español, sin errores de aplicación o CSP observados. Después del acceso autorizado se verificaron y reforzaron los controles del dominio descritos arriba; los permisos IAM y secretos privados del proveedor no se certifican.
- Cloudflare Pages: despliegue correcto del commit auditado. El check separado `Workers Builds: overroll` terminó en fallo, también presente en despliegues anteriores; no se afirma que todos los checks estén verdes ni se atribuye ese fallo a una vulnerabilidad. Revisar en la cuenta la necesidad de ese segundo despliegue y su configuración.

## Actualización de contenido incluida

| Juego | Resultado |
| --- | --- |
| Overwatch | Hudson añadido; 55 héroes. Ventajas y poderes modificados actualizados en los 9 idiomas soportados; 616 textos por idioma. Se conserva el retrato 3D de D.Mon. Nombres chinos contrastados con el catálogo regional; adaptaciones de mecánicas identificadas en la procedencia, sin presentarlas como traducción oficial literal. |
| Marvel Rivals | Nightcrawler, Estratega; 55 héroes y 110 parejas Team-Up. No se adelanta un personaje anunciado para una fecha posterior a la revisión. |
| VALORANT | Hush, Duelista; 30 agentes y nombres localizados. |
| Last Flag | Graffiti; 10 concursantes. |
| Paladins | Kasumi corregida a Flanco, también en el sincronizador para evitar que se revierta. |
| THE FINALS | Equipo actualizable: True Sight, Mimic Device y Translocator; Sonar Grenade en Medium; Recon Senses y Thermal Vision retirados de selección. |
| Apex | Roster y clases contrastados con las dos páginas oficiales: 28 leyendas, sin altas o cambios de rol pendientes detectados. |
| Deadlock | 44 personajes jugables contrastados; Nurse Harrow permanece incluida. |
| FragPunk, TF2 y PVZ GW2 | Repartos revisados; no se añaden personajes inexistentes para simular una actualización. |

## Referencias primarias

- [Advisory de Vite / launch-editor](https://github.com/vitejs/launch-editor/security/advisories/GHSA-587h-7wmj-h5pm).
- [Cloudflare Pages: cabeceras](https://developers.cloudflare.com/pages/configuration/headers/).
- [Cloudflare WAF y disponibilidad](https://developers.cloudflare.com/waf/).
- [Cloudflare: parámetros y disponibilidad de rate limiting](https://developers.cloudflare.com/waf/rate-limiting-rules/).
- [OWASP: prevención de XSS](https://cheatsheetseries.owasp.org/cheatsheets/Cross_Site_Scripting_Prevention_Cheat_Sheet.html).
- [Overwatch: parche de diciembre](https://overwatch.blizzard.com/en-us/news/patch-notes/live/2026/12/), [Hudson](https://overwatch.blizzard.com/es-mx/heroes/hudson/). Las fuentes por idioma están en `web/public/data/overwatch-texts/sources.json`.
- Las fuentes de cada juego y fecha de comprobación están registradas junto a sus catálogos en `web/public/assets/games/`.
