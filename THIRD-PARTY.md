# Redistributed dependencies

- **Microsoft.NETCore.App** and **Microsoft.AspNetCore.App**, linux-x64 10.0.16: copyright and third-party notices in `licenses/`.
- **System.IO.Packaging 10.0.16**: MIT, © Microsoft Corporation. In the **source ZIP**, the original notice is `licenses/System.IO.Packaging-THIRD-PARTY-NOTICES.TXT`. In the **Linux runtime archive**, read `licenses/Microsoft.NETCore.App-THIRD-PARTY-NOTICES.TXT`: the two notices contain identical text after normalizing CRLF/LF.
- **DocumentFormat.OpenXml** and **DocumentFormat.OpenXml.Framework 3.5.1**: their package manifests identify MIT and © Microsoft Corporation. The accompanying Open XML SDK license credits .NET Foundation and Contributors. **Source ZIP:** `src/Office/notices/OpenXML-SDK-LICENSE.txt`. **Linux runtime archive:** `app/ThirdParty/Office/OpenXML-SDK-LICENSE.txt`.

These are the upstream terms for the named third-party components; they do not designate a license for this project as a whole.

**Not redistributed (0.9.3 candidate):** The optional local English OCR feature uses a separately installed system Tesseract interpreter and its English traineddata, when the installation passes the application's checks. This archive does not include the executable, its supporting native libraries, or any traineddata. The packager does not download or install them.

**Not redistributed (0.9.4 candidate):** On-device dictation relies on the user's compatible browser and an already installed local speech language pack. Neither the browser, a recognizer, nor speech language data is shipped or installed by SkyPilot. These are separate from optional system Tesseract image OCR. In 0.9.4, already installed, verified English, Simplified Chinese or Traditional Chinese OCR data can be selected individually. The archive excludes all OCR executables, libraries and traineddata, including the Chinese research-only test data.
