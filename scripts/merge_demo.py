from moviepy import VideoFileClip, AudioFileClip, vfx

def merge_video_audio(video_path, audio_path, output_path):
    print(f"Loading video: {video_path}")
    video = VideoFileClip(video_path)
    
    print(f"Loading audio: {audio_path}")
    audio = AudioFileClip(audio_path)
    
    # If the video is shorter than the audio, loop or freeze the last frame. 
    # Usually we want the video to be sped up/slowed down or just cut.
    # To keep it simple, we'll set the audio of the video to the TTS audio.
    # If they are different lengths, we match the duration of the audio.
    
    # We apply speed effects to the video BEFORE attaching audio
    # so we don't accidentally slow down the voiceover!
    if video.duration < audio.duration:
        speed_factor = video.duration / audio.duration
        video = video.with_effects([vfx.MultiplySpeed(speed_factor)])
    elif video.duration > audio.duration:
        video = video.subclipped(0, audio.duration)
        
    final_video = video.with_audio(audio)
        
    print(f"Exporting to {output_path}...")
    final_video.write_videofile(output_path, fps=24, codec="libx264", audio_codec="aac")
    print("Done!")

if __name__ == "__main__":
    # We will use basic moviepy to merge
    merge_video_audio("demo_assets/demo_video.webm", "demo_assets/demo_audio.mp3", "demo_assets/munich_nlp_demo.mp4")
