package app.redflagged

import android.Manifest
import android.app.Activity
import android.app.role.RoleManager
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.view.inputmethod.InputMethodManager
import android.widget.EditText
import android.widget.RadioButton
import android.widget.RadioGroup
import android.widget.Toast

/** First-run consent, then one screen to switch on each kind of protection. */
class MainActivity : Activity() {
    private lateinit var prefs: Prefs

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        prefs = Prefs(this)
    }

    override fun onResume() {
        super.onResume()
        if (prefs.consented) showSetup() else showConsent()
    }

    private fun showConsent() {
        val ui = Ui(this)
        ui.title(getString(R.string.app_name))
        ui.note(getString(R.string.tagline))
        ui.heading(getString(R.string.consent_title))
        ui.body(getString(R.string.consent_text))
        languagePicker(ui)
        ui.button(getString(R.string.agree)) {
            prefs.consented = true
            showSetup()
        }
        ui.show()
    }

    private fun showSetup() {
        val ui = Ui(this)
        ui.title(getString(R.string.setup_title))

        ui.heading(getString(R.string.step_keyboard))
        ui.note(getString(R.string.step_keyboard_help))
        ui.button(getString(R.string.open_keyboard_settings)) {
            startActivity(Intent(Settings.ACTION_INPUT_METHOD_SETTINGS))
        }
        ui.button(getString(R.string.choose_keyboard)) {
            getSystemService(InputMethodManager::class.java).showInputMethodPicker()
        }

        ui.heading(getString(R.string.step_calls))
        ui.note(getString(R.string.step_calls_help))
        val roles = getSystemService(RoleManager::class.java)
        if (roles.isRoleHeld(RoleManager.ROLE_CALL_SCREENING)) {
            ui.body(getString(R.string.caller_app_set))
        } else {
            ui.button(getString(R.string.set_default_caller_app)) {
                startActivityForResult(roles.createRequestRoleIntent(RoleManager.ROLE_CALL_SCREENING), REQUEST_ROLE)
            }
        }
        callModePicker(ui)

        ui.heading(getString(R.string.step_notifications))
        if (notificationsAllowed()) {
            ui.body(getString(R.string.notifications_allowed))
        } else {
            ui.button(getString(R.string.allow_notifications)) {
                requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), REQUEST_NOTIFICATIONS)
            }
        }

        ui.note(getString(R.string.step_share))
        ui.button(getString(R.string.paste_and_check)) { checkClipboard() }

        ui.heading(getString(R.string.language_title))
        languagePicker(ui)

        ui.heading(getString(R.string.server_title))
        val server = EditText(this).apply {
            setText(prefs.server)
            isSingleLine = true
        }
        ui.column.addView(server)
        ui.button(getString(R.string.save)) {
            prefs.server = server.text.toString()
            prefs.apiKey = null // a different server needs its own device key
            Toast.makeText(this, R.string.saved, Toast.LENGTH_SHORT).show()
        }
        ui.show()
    }

    private fun callModePicker(ui: Ui) {
        ui.heading(getString(R.string.call_mode_title))
        val options = listOf(
            Logic.CallMode.ASK to R.string.call_mode_ask,
            Logic.CallMode.ALWAYS to R.string.call_mode_always,
            Logic.CallMode.OFF to R.string.call_mode_off,
        )
        val group = RadioGroup(this)
        for ((mode, label) in options) {
            group.addView(RadioButton(this).apply {
                id = mode.ordinal + 1
                text = getString(label)
                textSize = 17f
                isChecked = prefs.callMode == mode
            })
        }
        group.setOnCheckedChangeListener { _, checkedId -> prefs.callMode = Logic.CallMode.entries[checkedId - 1] }
        ui.column.addView(group)
    }

    private fun languagePicker(ui: Ui) {
        val languages = listOf("en" to "English", "hi" to "हिन्दी", "pa" to "ਪੰਜਾਬੀ", "hinglish" to "Hinglish")
        val group = RadioGroup(this).apply { orientation = RadioGroup.HORIZONTAL }
        languages.forEachIndexed { index, (code, label) ->
            group.addView(RadioButton(this).apply {
                id = index + 100
                text = label
                isChecked = prefs.language == code
            })
        }
        group.setOnCheckedChangeListener { _, checkedId -> prefs.language = languages[checkedId - 100].first }
        ui.column.addView(group)
    }

    private fun checkClipboard() {
        val text = clipboardText()
        if (text == null) {
            Toast.makeText(this, R.string.nothing_to_check, Toast.LENGTH_LONG).show()
            return
        }
        startActivity(Intent(this, CheckActivity::class.java).putExtra(Intent.EXTRA_TEXT, text))
    }

    private fun notificationsAllowed(): Boolean =
        Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU ||
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == REQUEST_ROLE) showSetup()
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        showSetup()
    }

    private companion object {
        const val REQUEST_ROLE = 1
        const val REQUEST_NOTIFICATIONS = 2
    }
}

/** Clipboard text as a check request, used by the keyboard as well. */
fun Context.clipboardText(): String? {
    val clip = getSystemService(ClipboardManager::class.java).primaryClip ?: return null
    if (clip.itemCount == 0) return null
    return clip.getItemAt(0).coerceToText(this)?.toString()?.takeIf { it.isNotBlank() }
}
