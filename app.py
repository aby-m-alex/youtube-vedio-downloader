from flask import Flask, request, jsonify, send_file, render_template, Response
import yt_dlp
import os
import uuid
import threading
import time
from flask_cors import CORS

app = Flask(__name__, static_folder='.', template_folder='.')
CORS(app)

DOWNLOAD_FOLDER = 'downloads'
if not os.path.exists(DOWNLOAD_FOLDER):
    os.makedirs(DOWNLOAD_FOLDER)

# Global dictionary to track progress
progress_store = {}

def progress_hook(d):
    task_id = d.get('info_dict', {}).get('task_id')
    if not task_id: return
    
    if d['status'] == 'downloading':
        p = d.get('_percent_str', '0%').replace('%','')
        progress_store[task_id] = {'status': 'downloading', 'progress': p}
    elif d['status'] == 'finished':
        progress_store[task_id] = {'status': 'processing', 'progress': '100'}

def run_download_task(url, format_type, task_id, filepath):
    if format_type == 'mp3':
        ydl_opts = {
            'format': 'bestaudio/best',
            'outtmpl': filepath.replace('.mp3', '.%(ext)s'),
            'quiet': True,
            'progress_hooks': [progress_hook],
        }
    else:
        ydl_opts = {
            'format': 'best[ext=mp4]/best',
            'outtmpl': filepath,
            'quiet': True,
            'progress_hooks': [progress_hook],
        }
    
    # Store task_id in info_dict for the hook
    ydl_opts['params'] = {'task_id': task_id}
    
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            # Inject task_id into the extraction context
            ydl.params['task_id'] = task_id
            ydl.download([url])
            
        # Find final file
        files_in_dir = os.listdir(DOWNLOAD_FOLDER)
        downloaded_file = None
        for f in files_in_dir:
            if f.startswith(task_id):
                downloaded_file = f
                break
        
        if downloaded_file:
            progress_store[task_id] = {'status': 'completed', 'filename': downloaded_file}
        else:
            progress_store[task_id] = {'status': 'error', 'error': 'File not found after download'}
            
    except Exception as e:
        progress_store[task_id] = {'status': 'error', 'error': str(e)}

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/info', methods=['POST'])
def get_video_info():
    data = request.json
    url = data.get('url')
    if not url:
        return jsonify({'error': 'URL is required'}), 400

    ydl_opts = {
        'quiet': True,
        'no_warnings': True,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info_dict = ydl.extract_info(url, download=False)
            video_title = info_dict.get('title', 'Video')
            thumbnail = info_dict.get('thumbnail', '')
            duration = info_dict.get('duration_string', '')
            
            return jsonify({
                'title': video_title,
                'thumbnail': thumbnail,
                'duration': duration
            })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/download', methods=['POST'])
def download_video():
    data = request.json
    url = data.get('url')
    format_type = data.get('format', 'mp4')

    if not url:
        return jsonify({'error': 'URL is required'}), 400

    task_id = str(uuid.uuid4())
    filename = f"{task_id}.{format_type}"
    filepath = os.path.join(DOWNLOAD_FOLDER, filename)

    progress_store[task_id] = {'status': 'starting', 'progress': '0'}
    
    # Start download in background
    thread = threading.Thread(target=run_download_task, args=(url, format_type, task_id, filepath))
    thread.start()

    return jsonify({'task_id': task_id})

@app.route('/api/progress/<task_id>')
def get_progress(task_id):
    progress = progress_store.get(task_id, {'status': 'not_found'})
    return jsonify(progress)

@app.route('/api/fetch/<task_id>/<filename>')
def fetch_file(task_id, filename):
    filepath = os.path.join(DOWNLOAD_FOLDER, filename)
    if os.path.exists(filepath):
        return send_file(filepath, as_attachment=True)
    return jsonify({'error': 'File not found'}), 404

if __name__ == '__main__':
    app.run(debug=True, port=5000)
