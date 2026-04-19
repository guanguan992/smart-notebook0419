// ============================================================
// 诊断
// ============================================================
window.addEventListener('DOMContentLoaded', function() {
    var sr = !!(window.SpeechRecognition || window.webkitSpeechRecognition);
    var md = !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
    var status = document.getElementById('recStatus');
    if (status) {
        status.textContent = 'SR:' + (sr?'✅':'❌') + ' MediaRec:' + (md?'✅':'❌');
    }
    console.log('SR:', sr, 'MediaDevices:', md);
});

// ============================================================
// 录音测试
// ============================================================
var mediaRecorder = null;
var audioChunks = [];

function toggleVoice() {
    var statusEl = document.getElementById('recStatus');
    var textEl = document.getElementById('noteText');

    console.log('toggleVoice called, current state:', mediaRecorder ? mediaRecorder.state : 'null');

    if (mediaRecorder && mediaRecorder.state === 'recording') {
        console.log('Stopping recording...');
        mediaRecorder.stop();
        statusEl.textContent = '⏹ 停止';
        return;
    }

    console.log('Requesting microphone...');
    statusEl.textContent = '🎤 请求麦克风权限...';

    navigator.mediaDevices.getUserMedia({ audio: true }).then(function(stream) {
        console.log('Microphone access granted!');
        audioChunks = [];

        try {
            var types = ['audio/webm', 'audio/webm;codecs=opus', 'audio/ogg', 'audio/mp4'];
            var selectedType = types.find(function(t) { return MediaRecorder.isTypeSupported(t); });
            console.log('Supported type:', selectedType || 'none found, using default');
            mediaRecorder = new MediaRecorder(stream, selectedType ? { mimeType: selectedType } : {});
        } catch(e) {
            console.log('MediaRecorder init error:', e);
            mediaRecorder = new MediaRecorder(stream);
        }

        console.log('MediaRecorder created, state:', mediaRecorder.state);

        mediaRecorder.ondataavailable = function(e) {
            console.log('ondataavailable, size:', e.data.size);
            if (e.data.size > 0) audioChunks.push(e.data);
        };

        mediaRecorder.onstart = function() {
            console.log('onstart fired');
            var btn = document.getElementById('voiceBtn');
            if (btn) { btn.className = 'recording'; btn.textContent = '⏹ 停止'; }
            statusEl.textContent = '🔴 录音中...';
        };

        mediaRecorder.onstop = function() {
            console.log('onstop fired, chunks:', audioChunks.length);
            var btn = document.getElementById('voiceBtn');
            if (btn) { btn.className = ''; btn.textContent = '🎤 语音输入'; }
            stream.getTracks().forEach(function(t) { t.stop(); });

            if (audioChunks.length === 0) {
                console.log('No audio recorded!');
                statusEl.textContent = '❌ 没有录到音频';
                return;
            }

            var mimeType = audioChunks[0].type || 'audio/webm';
            console.log('Creating blob, type:', mimeType);
            var blob = new Blob(audioChunks, { type: mimeType });
            console.log('Blob size:', blob.size, 'bytes');
            statusEl.textContent = '📤 上传中... (' + Math.round(blob.size/1024) + 'KB)';

            var formData = new FormData();
            formData.append('audio', blob, 'recording.webm');

            fetch('/api/speech-to-text', { method: 'POST', body: formData })
                .then(function(r) {
                    console.log('Response status:', r.status);
                    return r.json();
                })
                .then(function(data) {
                    console.log('Response data:', data);
                    if (data.text) {
                        textEl.value = (textEl.value || '') + data.text;
                        textEl.focus();
                        statusEl.textContent = '✅ ' + data.text.slice(0, 20);
                    } else {
                        statusEl.textContent = '❌ ' + (data.error || '识别失败');
                    }
                })
                .catch(function(err) {
                    console.error('Fetch error:', err);
                    statusEl.textContent = '❌ 网络错误: ' + err.message;
                });
        };

        mediaRecorder.onerror = function(e) {
            console.error('MediaRecorder error:', e);
            statusEl.textContent = '❌ 录音错误: ' + (e.error || e.message || 'unknown');
        };

        mediaRecorder.start();
        console.log('MediaRecorder started, state after start:', mediaRecorder.state);

    }).catch(function(err) {
        console.error('getUserMedia error:', err);
        statusEl.textContent = '❌ 麦克风: ' + err.message;
    });
}
