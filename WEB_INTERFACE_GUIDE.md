# DEIMv2 Web Interface Documentation

## Overview

The Flask-based web application provides a user-friendly interface to explore detection results stored in the SQLite database and view cropped detection images.

**Features:**
- Dashboard with statistics
- Browse and filter tracks by video, class, and confidence
- Search functionality
- Track detail view with all detections
- Image preview with best-confidence frames
- CSV export functionality
- Fully responsive design

## Quick Start

### 1. Start the Web Server

```bash
uv run python web_app.py
```

### 2. Access the Interface

Open your browser and navigate to:
```
http://localhost:5000
```

### 3. Configure Database Path (Optional)

By default, the app looks for the database at `output/detections.db`. To use a different path:

```bash
export DB_PATH=/path/to/detections.db
export IMAGE_ROOT=/path/to/video_detections
uv run python web_app.py
```

## Application Structure

```
web_app.py                    # Entry point
web/
├── __init__.py              # Package init
├── app.py                   # Flask app factory
├── config.py                # Configuration
├── models.py                # Data access layer (TrackRepository)
└── routes/
    ├── __init__.py
    └── api.py               # REST API endpoints
templates/
├── base.html                # Base template with navigation
└── index.html               # Main dashboard page
static/
├── css/
│   └── style.css            # Custom styling
└── js/
    ├── api-client.js        # API communication layer
    └── app.js               # Main application logic
```

## REST API Endpoints

All endpoints return JSON and are accessible at `http://localhost:5000/api/`

### 1. GET `/api/health`
Check if the server and database are accessible.

**Response:**
```json
{
  "status": "ok"
}
```

### 2. GET `/api/videos`
Get list of all videos with statistics.

**Response:**
```json
{
  "videos": [
    {
      "name": "atrium_video",
      "track_count": 68,
      "detection_count": 3201,
      "avg_confidence": 0.567,
      "classes": ["person", "car"],
      "class_distribution": {
        "person": 45,
        "car": 23
      }
    }
  ],
  "statistics": {
    "total_videos": 2,
    "total_tracks": 168,
    "total_detections": 7202,
    "avg_confidence": 0.567,
    "classes": {
      "person": 95,
      "car": 45
    }
  }
}
```

### 3. GET `/api/tracks`
Query tracks with filtering, sorting, and pagination.

**Query Parameters:**
- `video_name`: Filter by video name
- `class_name`: Filter by class (e.g., "person")
- `confidence_min`: Minimum average confidence (0-1)
- `confidence_max`: Maximum average confidence (0-1)
- `duration_min`: Minimum duration in seconds
- `duration_max`: Maximum duration in seconds
- `page`: Page number (default: 1)
- `per_page`: Results per page (default: 50, max: 500)
- `sort_by`: Sort field (track_id, class_name, avg_confidence, duration_sec)
- `sort_order`: Sort direction (asc, desc)

**Example:**
```
/api/tracks?video_name=atrium_video&class_name=person&confidence_min=0.5&page=1&per_page=50
```

**Response:**
```json
{
  "tracks": [
    {
      "track_id": 1,
      "video_name": "atrium_video",
      "class_name": "person",
      "start_frame": 100,
      "end_frame": 450,
      "total_frames": 350,
      "duration_sec": 14.0,
      "avg_confidence": 0.89,
      "max_confidence": 0.95,
      "image_path": "video_detections/atrium_video/track_1/frame_250_conf_0_95.jpg"
    }
  ],
  "pagination": {
    "total_tracks": 168,
    "page": 1,
    "per_page": 50,
    "total_pages": 4
  }
}
```

### 4. GET `/api/track/<track_id>`
Get complete details for a specific track including all detections.

**Response:**
```json
{
  "track": {
    "track_id": 1,
    "video_name": "atrium_video",
    "class_name": "person",
    "total_frames": 350,
    "duration_sec": 14.0,
    "avg_confidence": 0.89,
    "max_confidence": 0.95,
    "image_path": "video_detections/atrium_video/track_1/frame_250_conf_0_95.jpg"
  },
  "detections": [
    {
      "detection_id": 1001,
      "frame_id": 100,
      "timestamp": 4.0,
      "x1": 150, "y1": 200, "x2": 250, "y2": 450,
      "confidence": 0.87,
      "image_path": "video_detections/atrium_video/track_1/frame_100_conf_0_87.jpg"
    }
  ],
  "summary": {
    "detection_count": 350,
    "avg_confidence": 0.89,
    "min_confidence": 0.71,
    "max_confidence": 0.95
  }
}
```

### 5. GET `/api/image/<path>`
Serve cropped detection image.

**Parameters:**
- `path`: Relative image path from database (e.g., `video_detections/atrium_video/track_1/frame_100_conf_0_87.jpg`)

**Returns:** JPEG image with 24-hour browser caching

### 6. GET `/api/statistics`
Get global or per-video statistics.

**Query Parameters:**
- `video_name`: Optional, returns stats for specific video

**Response:**
```json
{
  "global": {
    "track_count": 168,
    "detection_count": 7202,
    "avg_confidence": 0.567
  },
  "per_video": [
    {
      "video_name": "atrium_video",
      "track_count": 68,
      "detection_count": 3201,
      "avg_confidence": 0.567,
      "classes": ["person", "car"]
    }
  ]
}
```

### 7. GET `/api/search`
Search tracks by query string.

**Query Parameters:**
- `q`: Search query (matches class name or track ID)
- `video_name`: Optional filter by video

**Response:**
```json
{
  "results": [
    {
      "track_id": 1,
      "video_name": "atrium_video",
      "class_name": "person"
    }
  ],
  "total_results": 42
}
```

### 8. GET `/api/export/csv`
Export filtered tracks as CSV file.

**Query Parameters:** Same as `/api/tracks`

**Returns:** CSV file download with fields:
- track_id
- video_name
- class_name
- duration_sec
- total_frames
- avg_confidence
- max_confidence

## Frontend Components

### Dashboard Page

**Sections:**

1. **Statistics Cards**
   - Total Videos
   - Total Tracks
   - Total Detections
   - Average Confidence

2. **Video Browser**
   - Click video cards to filter tracks
   - Shows per-video statistics
   - Displays class distribution

3. **Track Browser**
   - Filterable table of all tracks
   - Filters: Video, Class, Min Confidence
   - Sorting and pagination
   - Quick view button for each track

4. **Quick Search**
   - Search by class name or track ID
   - Results displayed inline

5. **Track Detail Modal**
   - Comprehensive track information
   - Best-confidence frame image
   - All detection records (first 20 shown)
   - Frame-by-frame statistics

## Configuration

### Environment Variables

```bash
# Database path (default: output/detections.db)
export DB_PATH=/path/to/detections.db

# Image root directory (default: output/video_detections)
export IMAGE_ROOT=/path/to/video_detections

# Flask environment (development or production)
export FLASK_ENV=development

# Server host and port
export FLASK_HOST=127.0.0.1
export FLASK_PORT=5000
```

### config.py Settings

```python
DATABASE_PATH          # SQLite database file location
IMAGE_ROOT            # Root directory for detection images
MAX_RESULTS_PER_PAGE  # Maximum results per API call (500)
DEFAULT_PAGINATION    # Default results per page (50)
```

## Development

### Add Custom Styling

Edit `static/css/style.css` to customize colors, fonts, and layout.

### Add New API Endpoints

1. Add route to `web/routes/api.py`
2. Update `APIClient` in `static/js/api-client.js`
3. Update UI components in `static/js/app.js`

### Add New Templates

Create new HTML file in `templates/`:

```html
{% extends "base.html" %}

{% block title %}Page Title{% endblock %}

{% block content %}
<!-- Your content here -->
{% endblock %}

{% block extra_js %}
<script>
// Additional scripts
</script>
{% endblock %}
```

## Performance Considerations

### Database Optimization

- All necessary indexes are created automatically by `db_manager.py`
- Pagination enforced (max 500 results per request)
- Complex queries load all data and filter in memory (acceptable for current dataset size)

### Frontend Optimization

- Bootstrap and libraries loaded from CDN
- Responsive design adapts to all screen sizes
- Image caching with 24-hour TTL
- No database polling, only on-demand requests

### Scaling Recommendations

For databases with > 100,000 detections:
1. Implement server-side filtering in `web/models.py`
2. Add Redis caching layer for statistics
3. Implement image thumbnail generation
4. Consider pagination at database level with LIMIT/OFFSET

## Troubleshooting

### Database Not Found Error

**Symptom:** "HTTP 503: Database not found"

**Solutions:**
1. Ensure detection script has run: `uv run python detect_video.py --track`
2. Check DB_PATH environment variable
3. Verify `output/detections.db` exists

### Images Not Displaying

**Symptom:** "Image not found" errors

**Solutions:**
1. Verify IMAGE_ROOT is correct
2. Check that detection images exist in `output/video_detections/`
3. Ensure file permissions allow reading

### Port Already in Use

**Symptom:** "Address already in use"

**Solutions:**
```bash
# Use different port
export FLASK_PORT=5001
uv run python web_app.py

# Or kill existing process
lsof -i :5000 | grep LISTEN | awk '{print $2}' | xargs kill -9
```

### Slow Performance

**Symptoms:** Slow page loads or API responses

**Solutions:**
1. Check browser network tab for bottleneck
2. Ensure database path is on fast storage (not NFS)
3. Reduce per_page parameter for large datasets
4. Check database size with `ls -lh output/detections.db`

## Security Notes

- Image paths are validated to prevent directory traversal
- All user input is escaped for HTML display
- Database is read-only from web app perspective
- No file uploads or modifications allowed
- Development server is not suitable for internet exposure

For production deployment:
1. Use Gunicorn or uWSGI WSGI server
2. Place behind Nginx reverse proxy
3. Enable HTTPS with SSL certificates
4. Set `FLASK_ENV=production`
5. Use strong secret keys for any session data

## Browser Compatibility

- Modern browsers (Chrome, Firefox, Safari, Edge)
- Mobile-friendly responsive design
- Tested on Chrome 120+, Firefox 121+

## Support and Troubleshooting

For issues with the web interface:

1. Check browser console (F12 > Console tab) for JavaScript errors
2. Check server logs for Flask errors
3. Verify database connection with `/api/health` endpoint
4. Test API manually with curl:
   ```bash
   curl http://localhost:5000/api/videos
   ```

## Next Steps

### Potential Enhancements

1. **Advanced Visualizations**
   - Confidence score graphs per track
   - Frame timeline visualization
   - Class distribution charts

2. **Data Export**
   - JSON export format
   - Bulk track export
   - Report generation

3. **User Management**
   - Track bookmarks/favorites
   - Custom queries saved
   - User-specific filters

4. **Integration**
   - Webhook support for new detections
   - Real-time notification updates
   - Batch processing API

5. **Performance**
   - Database query optimization
   - Redis caching layer
   - Image thumbnail generation

## License

Part of the DEIMv2 Video Detection project.
