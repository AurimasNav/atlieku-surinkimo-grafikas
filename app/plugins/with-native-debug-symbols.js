// Puts the native libraries' symbol tables into release bundles, so Google Play can show readable
// native stack traces for crashes and ANRs. Gradle extracts them into the bundle's metadata; the
// libraries in the app stay stripped, so the download size doesn't change.
//
// The Android Gradle plugin only finds symbols in the copies of the libraries that go into the app,
// and React Native's packages have those stripped (Hermes). The same packages also hold an
// unstripped copy of the same build for linking against ("prefab"), so its symbols are added here.
//
// The release workflow checks the final AAB with scripts/native_symbols.py. Some dependencies
// (Fresco, AndroidX) only ship stripped. Expo Core and SQLite are built from source to keep theirs.
//
// expo-build-properties (SDK 58) has no option for this, only `doNotStrip`.
// SYMBOL_TABLE (function names) rather than FULL keeps the bundle small; it is what Play needs to
// symbolicate stack traces.
const { withAppBuildGradle } = require('expo/config-plugins');

const NDK_CONFIG = `
            ndk {
                debugSymbolLevel = 'SYMBOL_TABLE'
            }`;

const PREFAB_SYMBOLS = `
// Added by plugins/with-native-debug-symbols.js: symbols of the prebuilt React Native libraries.
tasks.matching { it.name == 'extractReleaseNativeSymbolTables' }.configureEach { task ->
    def aars = configurations.releaseRuntimeClasspath.incoming.artifactView {
        attributes { attribute(Attribute.of('artifactType', String), 'aar') }
        componentFilter {
            it instanceof org.gradle.api.artifacts.component.ModuleComponentIdentifier &&
                it.group in ['com.facebook.react', 'com.facebook.hermes']
        }
    }.files
    def ndkDirectory = androidComponents.sdkComponents.ndkDirectory
    task.inputs.files(aars).withPropertyName('prefabAars').withPathSensitivity(PathSensitivity.NAME_ONLY)
    task.doLast {
        def objcopy = ndkDirectory.get().asFileTree
            .matching { include 'toolchains/llvm/prebuilt/*/bin/llvm-objcopy*' }.files.first()
        def shipped = task.strippedNativeLibs.get().asFileTree.files.collect { it.parentFile.name + '/' + it.name } as Set
        aars.each { aar ->
            def zip = new java.util.zip.ZipFile(aar)
            try {
                zip.entries().each { entry ->
                    def match = entry.name =~ '^prefab/modules/[^/]+/libs/android[.]([^/]+)/([^/]+[.]so)$'
                    if (!match) return
                    def library = match[0][1] + '/' + match[0][2]
                    def symbols = new File(task.outputDir.get().asFile, library + '.sym')
                    if (!(library in shipped) || symbols.exists()) return
                    def unstripped = new File(task.temporaryDir, match[0][2])
                    zip.getInputStream(entry).withCloseable { input -> unstripped.withOutputStream { it << input } }
                    symbols.parentFile.mkdirs()
                    task.execOperations.exec {
                        commandLine objcopy, '--strip-debug', unstripped, symbols
                    }
                    unstripped.delete()
                }
            } finally {
                zip.close()
            }
        }
    }
}
`;

function addNativeDebugSymbols(gradle) {
  if (gradle.includes('debugSymbolLevel')) return gradle;

  const updated = gradle.replace(/(buildTypes\s*\{[\s\S]*?\brelease\s*\{)/, (match) => match + NDK_CONFIG);
  if (updated === gradle) {
    throw new Error('with-native-debug-symbols: android/app/build.gradle no longer matches the expected template');
  }
  return updated + PREFAB_SYMBOLS;
}

module.exports = function withNativeDebugSymbols(config) {
  return withAppBuildGradle(config, (mod) => {
    mod.modResults.contents = addNativeDebugSymbols(mod.modResults.contents);
    return mod;
  });
};

module.exports.addNativeDebugSymbols = addNativeDebugSymbols;
