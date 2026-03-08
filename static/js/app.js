/**
 * Main Application Logic for DEIMv2 Detection Results Viewer
 */

const app = {
    state: {
        currentPage: 1,
        currentFilters: {},
        selectedTrack: null,
        videos: [],
        classes: new Set()
    },

    /**
     * Initialize the application
     */
    async init() {
        console.log('Initializing DEIMv2 Detection Viewer...');

        try {
            // Load initial data
            await this.loadStatistics();
            await this.loadVideos();
            await this.loadTracks();

            // Setup event listeners
            this.setupEventListeners();

            console.log('Application initialized successfully');
        } catch (error) {
            console.error('Failed to initialize application:', error);
            this.showError('Failed to load application data');
        }
    },

    /**
     * Load and display statistics
     */
    async loadStatistics() {
        try {
            const data = await APIClient.getStatistics();

            document.getElementById('stat-videos').textContent = data.statistics.total_videos;
            document.getElementById('stat-tracks').textContent = data.statistics.total_tracks;
            document.getElementById('stat-detections').textContent = data.statistics.total_detections;
            document.getElementById('stat-confidence').textContent =
                (data.statistics.avg_confidence || 0).toFixed(3);

            // Build class list
            data.statistics.classes && Object.keys(data.statistics.classes).forEach(cls => {
                this.state.classes.add(cls);
            });
        } catch (error) {
            console.error('Failed to load statistics:', error);
        }
    },

    /**
     * Load and populate video list
     */
    async loadVideos() {
        try {
            const data = await APIClient.getVideos();

            this.state.videos = data.videos || [];

            // Populate video selector
            const videoSelect = document.getElementById('filter-video');
            this.state.videos.forEach(video => {
                const option = document.createElement('option');
                option.value = video.name;
                option.textContent = `${video.name} (${video.track_count} tracks)`;
                videoSelect.appendChild(option);
            });

            // Populate class selector
            const classSelect = document.getElementById('filter-class');
            Array.from(this.state.classes).sort().forEach(cls => {
                const option = document.createElement('option');
                option.value = cls;
                option.textContent = cls;
                classSelect.appendChild(option);
            });

            // Render video cards
            this.renderVideoCards();
        } catch (error) {
            console.error('Failed to load videos:', error);
        }
    },

    /**
     * Render video statistics cards
     */
    renderVideoCards() {
        const container = document.getElementById('videos-container');
        container.innerHTML = '';

        this.state.videos.forEach(video => {
            const card = document.createElement('div');
            card.className = 'col-md-6 col-lg-4 mb-3';
            card.innerHTML = `
                <div class="card h-100 cursor-pointer hover-shadow" style="cursor: pointer;"
                     onclick="app.filterByVideo('${video.name}')">
                    <div class="card-body">
                        <h5 class="card-title">
                            <i class="fas fa-film me-2"></i>${video.name}
                        </h5>
                        <div class="row text-center">
                            <div class="col-6">
                                <small class="text-muted">Tracks</small>
                                <p class="h6">${video.track_count}</p>
                            </div>
                            <div class="col-6">
                                <small class="text-muted">Detections</small>
                                <p class="h6">${video.detection_count}</p>
                            </div>
                        </div>
                        <small class="text-success">
                            Avg Conf: ${(video.avg_confidence || 0).toFixed(3)}
                        </small>
                        <div class="mt-2">
                            <small class="text-muted">Classes: ${video.classes.join(', ')}</small>
                        </div>
                    </div>
                </div>
            `;
            container.appendChild(card);
        });
    },

    /**
     * Load and display tracks
     */
    async loadTracks(page = 1, filters = {}) {
        try {
            const response = await APIClient.getTracks(filters, { page, per_page: 50 });

            this.renderTracksTable(response.tracks);
            this.renderPagination(response.pagination, filters);
            this.state.currentPage = page;
            this.state.currentFilters = filters;
        } catch (error) {
            console.error('Failed to load tracks:', error);
            this.showError('Failed to load tracks');
        }
    },

    /**
     * Render tracks table
     */
    renderTracksTable(tracks) {
        const tbody = document.getElementById('tracks-tbody');
        tbody.innerHTML = '';

        if (tracks.length === 0) {
            tbody.innerHTML = '<tr><td colspan="8" class="text-center text-muted">No tracks found</td></tr>';
            return;
        }

        tracks.forEach(track => {
            const row = document.createElement('tr');
            row.innerHTML = `
                <td>
                    <a href="#" onclick="app.showTrackDetail(${track.track_id}); return false;">
                        #${track.track_id}
                    </a>
                </td>
                <td>${track.video_name}</td>
                <td>
                    <span class="badge bg-primary">${track.class_name}</span>
                </td>
                <td>${(track.duration_sec || 0).toFixed(2)}</td>
                <td>${track.total_frames}</td>
                <td>
                    <span class="badge bg-info">${(track.avg_confidence || 0).toFixed(3)}</span>
                </td>
                <td>
                    <span class="badge bg-success">${(track.max_confidence || 0).toFixed(3)}</span>
                </td>
                <td>
                    <button class="btn btn-sm btn-outline-primary"
                            onclick="app.showTrackDetail(${track.track_id})">
                        <i class="fas fa-eye"></i> View
                    </button>
                </td>
            `;
            tbody.appendChild(row);
        });
    },

    /**
     * Render pagination controls
     */
    renderPagination(pagination, filters) {
        const container = document.getElementById('pagination');
        container.innerHTML = '';

        if (pagination.total_pages <= 1) return;

        const nav = document.createElement('nav');
        nav.innerHTML = `<ul class="pagination justify-content-center"></ul>`;

        const ul = nav.querySelector('ul');

        // Previous button
        const prevLi = document.createElement('li');
        prevLi.className = `page-item ${pagination.page === 1 ? 'disabled' : ''}`;
        prevLi.innerHTML = `
            <a class="page-link" href="#" onclick="app.loadTracks(${pagination.page - 1}, app.state.currentFilters); return false;">
                Previous
            </a>
        `;
        ul.appendChild(prevLi);

        // Page numbers
        const startPage = Math.max(1, pagination.page - 2);
        const endPage = Math.min(pagination.total_pages, pagination.page + 2);

        for (let i = startPage; i <= endPage; i++) {
            const li = document.createElement('li');
            li.className = `page-item ${i === pagination.page ? 'active' : ''}`;
            li.innerHTML = `
                <a class="page-link" href="#" onclick="app.loadTracks(${i}, app.state.currentFilters); return false;">
                    ${i}
                </a>
            `;
            ul.appendChild(li);
        }

        // Next button
        const nextLi = document.createElement('li');
        nextLi.className = `page-item ${pagination.page === pagination.total_pages ? 'disabled' : ''}`;
        nextLi.innerHTML = `
            <a class="page-link" href="#" onclick="app.loadTracks(${pagination.page + 1}, app.state.currentFilters); return false;">
                Next
            </a>
        `;
        ul.appendChild(nextLi);

        container.appendChild(nav);
    },

    /**
     * Show track detail modal
     */
    async showTrackDetail(trackId) {
        try {
            const data = await APIClient.getTrackDetail(trackId);
            const track = data.track;
            const detections = data.detections;
            const summary = data.summary;

            this.state.selectedTrack = trackId;

            let html = `
                <div class="row mb-4">
                    <div class="col-md-6">
                        <h5>Track Information</h5>
                        <table class="table table-sm">
                            <tr><td><strong>Track ID</strong></td><td>#${track.track_id}</td></tr>
                            <tr><td><strong>Video</strong></td><td>${track.video_name}</td></tr>
                            <tr><td><strong>Class</strong></td><td><span class="badge bg-primary">${track.class_name}</span></td></tr>
                            <tr><td><strong>Frames</strong></td><td>${track.total_frames}</td></tr>
                            <tr><td><strong>Duration</strong></td><td>${(track.duration_sec || 0).toFixed(2)}s</td></tr>
                        </table>
                    </div>
                    <div class="col-md-6">
                        <h5>Statistics</h5>
                        <table class="table table-sm">
                            <tr><td><strong>Avg Confidence</strong></td><td>${(summary.avg_confidence || 0).toFixed(3)}</td></tr>
                            <tr><td><strong>Max Confidence</strong></td><td>${(summary.max_confidence || 0).toFixed(3)}</td></tr>
                            <tr><td><strong>Min Confidence</strong></td><td>${(summary.min_confidence || 0).toFixed(3)}</td></tr>
                            <tr><td><strong>Detections</strong></td><td>${summary.detection_count}</td></tr>
                        </table>
                    </div>
                </div>
            `;

            if (track.image_path) {
                html += `
                    <div class="row mb-4">
                        <div class="col-12">
                            <h5>Best Confidence Frame</h5>
                            <img src="${APIClient.getImageURL(track.image_path)}"
                                 class="img-fluid" style="max-height: 300px;" alt="Track image">
                            <small class="text-muted d-block mt-2">Max confidence: ${(track.max_confidence || 0).toFixed(3)}</small>
                        </div>
                    </div>
                `;
            }

            // Add detections table
            if (detections && detections.length > 0) {
                html += `
                    <h5>Detections (${detections.length})</h5>
                    <div class="table-responsive">
                        <table class="table table-sm table-striped">
                            <thead>
                                <tr>
                                    <th>Frame</th>
                                    <th>Time (s)</th>
                                    <th>Confidence</th>
                                    <th>BBox</th>
                                </tr>
                            </thead>
                            <tbody>
                `;

                detections.slice(0, 20).forEach(det => {
                    html += `
                        <tr>
                            <td>${det.frame_id}</td>
                            <td>${(det.timestamp || 0).toFixed(2)}</td>
                            <td><span class="badge bg-info">${(det.confidence || 0).toFixed(3)}</span></td>
                            <td><small>${det.x1.toFixed(0)},${det.y1.toFixed(0)},${det.x2.toFixed(0)},${det.y2.toFixed(0)}</small></td>
                        </tr>
                    `;
                });

                html += `
                            </tbody>
                        </table>
                    </div>
                `;

                if (detections.length > 20) {
                    html += `<small class="text-muted">Showing 20 of ${detections.length} detections</small>`;
                }
            }

            document.getElementById('trackModalBody').innerHTML = html;

            const modal = new bootstrap.Modal(document.getElementById('trackModal'));
            modal.show();
        } catch (error) {
            console.error('Failed to load track detail:', error);
            this.showError('Failed to load track details');
        }
    },

    /**
     * Setup event listeners
     */
    setupEventListeners() {
        // Filter button
        document.getElementById('filter-btn').addEventListener('click', () => {
            const filters = {
                video_name: document.getElementById('filter-video').value || undefined,
                class_name: document.getElementById('filter-class').value || undefined,
                confidence_min: document.getElementById('filter-confidence').value || undefined
            };
            this.loadTracks(1, filters);
        });

        // Search button
        document.getElementById('search-btn').addEventListener('click', () => {
            this.performSearch();
        });

        // Enter key in search
        document.getElementById('search-query').addEventListener('keypress', (e) => {
            if (e.key === 'Enter') this.performSearch();
        });

        // Export button
        document.getElementById('export-track-btn').addEventListener('click', () => {
            APIClient.exportCSV(this.state.currentFilters);
        });
    },

    /**
     * Perform search
     */
    async performSearch() {
        const query = document.getElementById('search-query').value.trim();
        if (!query) {
            document.getElementById('search-results').innerHTML = '';
            return;
        }

        try {
            const data = await APIClient.search(query);
            let html = `<p class="text-muted">Found ${data.total_results} result(s)</p>`;

            if (data.results && data.results.length > 0) {
                html += '<ul class="list-group">';
                data.results.forEach(result => {
                    html += `
                        <li class="list-group-item">
                            <strong>Track #${result.track_id}</strong> - ${result.class_name}
                            <small class="text-muted d-block">${result.video_name}</small>
                            <button class="btn btn-sm btn-primary mt-2"
                                    onclick="app.showTrackDetail(${result.track_id})">
                                View Details
                            </button>
                        </li>
                    `;
                });
                html += '</ul>';
            }

            document.getElementById('search-results').innerHTML = html;
        } catch (error) {
            console.error('Search failed:', error);
            this.showError('Search failed');
        }
    },

    /**
     * Filter by video
     */
    filterByVideo(videoName) {
        document.getElementById('filter-video').value = videoName;
        document.getElementById('filter-btn').click();
    },

    /**
     * Show error message
     */
    showError(message) {
        const alert = document.createElement('div');
        alert.className = 'alert alert-danger alert-dismissible fade show';
        alert.innerHTML = `
            ${message}
            <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
        `;
        document.body.insertBefore(alert, document.body.firstChild);
    }
};
