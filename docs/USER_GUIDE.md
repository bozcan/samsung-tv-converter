# TV Converter: user guide

This guide is for everyone. You don't need to know anything about programming.

TV Converter fixes video files that your Samsung TV won't play properly:

- **No sound** (the TV says "audio not supported")
- **The video won't play** ("not supported")
- **Strange green or purple colors** (Dolby Vision files)

It only changes the part of the file that is a problem. Usually that's just the sound, which takes a minute or two.
Your original files are never changed. The app makes new copies.

---

## 1. Install

You need a Windows 10 or 11 PC.

### Option A: installer (easiest)

1. Open the project's **Releases** page on GitHub. It's on the right side of the main project page.
2. Under the newest version, click **`TVConverter-Setup-x.y.z.exe`** to download it.
3. Open the downloaded file.
4. Windows may show a blue box saying **"Windows protected your PC"**. This is normal for free apps that aren't signed by a big company.
   Click **More info**, then **Run anyway**.
5. Click **Next** a few times, then **Install**. You don't need an admin password.
6. A **TV Converter** icon appears on your Desktop and in the Start menu.

### Option B: without the installer

Use this if there's no installer on the Releases page, or the installer doesn't work for you.

1. On the main project page, click the green **Code** button, then **Download ZIP**.
2. Open your Downloads folder. Right-click the ZIP file, choose **Extract All…**, then click **Extract**.
3. In the extracted folder, double-click **`Install.bat`**.
   If Windows shows "Windows protected your PC", click **More info**, then **Run anyway**.
4. A black window opens and downloads what the app needs:
   - Python, the language the app is written in, only if you don't have it yet;
   - the app's screen components;
   - FFmpeg, the video engine.

   This is about 350 MB, so it can take 5–15 minutes. Wait until it says **"TV Converter is installed"**, then press any key.
5. A **TV Converter** icon appears on your Desktop and in the Start menu. You can delete the ZIP and the extracted folder now.

To remove an Option B install, extract the ZIP again and double-click **`Uninstall.bat`**.

---

## 2. Convert videos

1. Open **TV Converter**.
2. **Drag your video files**, or a whole folder, into the big list. You can also click **Add files…**.
3. Each file shows what will happen to it:

   | Action | Meaning |
   |---|---|
   | **Fix audio only** | The sound is converted. The picture is copied as it is, which is fast. |
   | **Re-encode video** | The TV can't play the picture, so it's converted. This is slower. |
   | **Already compatible** | The file plays as it is. With "Copy files that need no changes…" ticked, it's simply copied to the output folder. |

   Hover over the **Action** of a file to see exactly what happens to each audio and subtitle track.
4. **Output folder:** click **Browse…** and pick where the new files should go, for example a USB stick.
   If you leave it empty, a `TV` folder is made next to each video.
5. Click **Convert**. The **Status** column shows progress and time left. You can **Pause** or **Cancel** at any time.
6. The new files are named like `Movie.tv.mkv`. Copy them to a USB stick or your media server, then play them on the TV.

> **Tip:** not sure if it will work? Right-click a file and choose **Make 30-second test clip**.
> You get a short `Movie.test.mkv` that you can try on the TV first.

> **Tip:** to see which of your files the TV can play, without converting, click **Scan report…**.

---

## 3. The settings, in plain words

You can leave everything at its default. These settings are for when you want something different.

| Setting | What it does |
|---|---|
| **Resolution** | *Original* keeps the size. Pick *1080p* or *720p* to make big 4K files much smaller. The picture gets slightly less sharp. |
| **Quality** | *Original* keeps the picture untouched. *High*, *Medium* and *Small* make the file smaller, with lower quality as you go down. |
| **Audio fix** | The sound format used when the sound must be converted. Leave it at *E-AC3*. |
| **Container** | *MKV* works best. Pick *MP4* only if another device needs MP4. |
| **Languages** | Type for example `en, tr` to keep only English and Turkish audio and subtitles. Leave it empty to keep everything. |
| **Add subtitle files** | Subtitle files next to the video (`Movie.srt`, `Movie.en.srt`) are put inside the new file. |
| **Encoding** | If subtitle letters look wrong on the TV (for example `Ã¼` instead of `ü`), pick your language's encoding here. |
| **Strip Dolby Vision metadata** | Only for Dolby Vision files that still look wrong. Usually not needed. |
| **DV5 brightness** | Only for Dolby Vision "profile 5" files, which show green or purple. If the converted film looks too dark, pick *Brighter* or *Brightest*. |
| **When done** | Show a notification, or shut down the PC when everything is finished. Handy for overnight conversions. |

Right-click a file to give only that file a different Resolution or Quality.
The app remembers your settings for next time.

---

## 4. Problems and answers

**The TV still says "audio not supported".**
Make sure you're playing the new `.tv.mkv` file, not the original.

**The colors are green or purple.**
That's a Dolby Vision profile 5 file. The app converts these automatically (Action: *Re-encode video*). Play the new file.

**The converted Dolby Vision film is too dark.**
Set **DV5 brightness** to *Brighter* and convert it again. Use a 30-second test clip to compare quickly.

**Converting is very slow.**
Fixing only the audio takes about a minute. Re-encoding the video of a 4K film can take an hour or more, depending on your PC.
An NVIDIA, Intel or AMD graphics card makes it much faster, and the app uses it automatically.
Dolby Vision profile 5 files are always converted on the processor and are the slowest.

**It says "ffmpeg not found".**
Reinstall the app. With Option B, run `Install.bat` again.

**Something else went wrong.**
If a file says **Failed**, hover the mouse over it to see the error message. You can report it on the project's **Issues** page on GitHub.
Please include the message and which TV you have.

---

## 5. Which TVs does it work for?

It was tested on a **Samsung QE75Q70R (2019)**. Other Samsung TVs from 2018–2019 probably have the same limits,
but they haven't been tested. If you try another model, please tell us on the Issues page what worked.
