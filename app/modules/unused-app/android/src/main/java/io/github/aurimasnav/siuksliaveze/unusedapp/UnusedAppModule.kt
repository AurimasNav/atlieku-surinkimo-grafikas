package io.github.aurimasnav.siuksliaveze.unusedapp

import android.os.Build
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

/** Whether Android pauses the app when nobody opens it for months (src/lib/unused-app.ts). */
class UnusedAppModule : Module() {
  override fun definition() = ModuleDefinition {
    Name("UnusedApp")

    // What androidx's PackageManagerCompat.getUnusedAppRestrictionsStatus reads from Android 12 on.
    Function("isPausedIfUnused") {
      val packageManager = appContext.reactContext?.packageManager
      Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && packageManager?.isAutoRevokeWhitelisted == false
    }
  }
}
