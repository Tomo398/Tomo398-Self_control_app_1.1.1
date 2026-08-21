# Tomo398-Self_control_app_1.1.1
This is a new endeavor to make me confortable and happy.

## Windowsでの常駐と通知

`start_selfcontrol_app.bat` をダブルクリックすると、コンソール画面を残さずに起動します。
画面右上の閉じるボタンを押してもアプリは終了せず、Windowsの通知領域でリマインドを監視します。
画面を再度開くか完全に終了する場合は、通知領域のアイコンをクリックまたは右クリックしてください。

Windowsへのサインイン時に自動起動するには、`Win + R` で `shell:startup` を開き、
そのフォルダーに `start_selfcontrol_app.bat` のショートカットを置きます。

Windows側で通知を無効にしている場合は、Windowsの「設定 > システム > 通知」で
Selfcontrol Planner（またはPython）の通知を許可してください。

B予定は開始時刻の10分前に自動通知されます。通知する何分前かは、
アプリの「設定 > Windows通知リマインド > B予定の自動通知」で変更できます。
