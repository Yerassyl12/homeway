// Подпись release-сборки Android своим ключом. Ключ и пароли — НЕ в проекте:
// ~/.gradle/gradle.properties: HOMEWAY_UPLOAD_STORE_FILE, HOMEWAY_UPLOAD_STORE_PASSWORD,
// HOMEWAY_UPLOAD_KEY_ALIAS, HOMEWAY_UPLOAD_KEY_PASSWORD. Без них release подписывается debug-ключом
// (так Expo делает по умолчанию) — такую сборку водителям не раздаём.
const { withAppBuildGradle } = require('expo/config-plugins')

const SIGNING = `
        release {
            if (project.hasProperty('HOMEWAY_UPLOAD_STORE_FILE')) {
                storeFile file(HOMEWAY_UPLOAD_STORE_FILE)
                storePassword HOMEWAY_UPLOAD_STORE_PASSWORD
                keyAlias HOMEWAY_UPLOAD_KEY_ALIAS
                keyPassword HOMEWAY_UPLOAD_KEY_PASSWORD
            }
        }`

module.exports = function withReleaseSigning(config) {
  return withAppBuildGradle(config, (cfg) => {
    let gradle = cfg.modResults.contents
    if (gradle.includes('HOMEWAY_UPLOAD_STORE_FILE')) return cfg
    gradle = gradle.replace(/signingConfigs\s*\{/, (m) => `${m}${SIGNING}`)
    gradle = gradle.replace(
      /(buildTypes\s*\{[\s\S]*?release\s*\{[\s\S]*?)signingConfig signingConfigs\.debug/,
      "$1signingConfig project.hasProperty('HOMEWAY_UPLOAD_STORE_FILE') ? signingConfigs.release : signingConfigs.debug",
    )
    cfg.modResults.contents = gradle
    return cfg
  })
}
