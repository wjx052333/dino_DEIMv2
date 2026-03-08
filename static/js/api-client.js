/**
 * API Client for DEIMv2 Detection Results Viewer
 * Handles all communication with Flask backend
 */

const APIClient = {
    baseURL: '/api',

    /**
     * Make a GET request to the API
     */
    async get(endpoint, params = {}) {
        const url = new URL(this.baseURL + endpoint, window.location.origin);
        Object.keys(params).forEach(key => {
            if (params[key] !== null && params[key] !== undefined && params[key] !== '') {
                url.searchParams.append(key, params[key]);
            }
        });

        try {
            const response = await fetch(url.toString());
            if (!response.ok) {
                throw new Error(`HTTP ${response.status}: ${response.statusText}`);
            }
            return await response.json();
        } catch (error) {
            console.error('API Error:', error);
            throw error;
        }
    },

    /**
     * Get list of all videos
     */
    getVideos() {
        return this.get('/videos');
    },

    /**
     * Get tracks with filtering and pagination
     */
    getTracks(filters = {}, pagination = {}) {
        const params = {
            ...filters,
            page: pagination.page || 1,
            per_page: pagination.per_page || 50,
            sort_by: pagination.sort_by || 'track_id',
            sort_order: pagination.sort_order || 'desc'
        };
        return this.get('/tracks', params);
    },

    /**
     * Get details for a specific track
     */
    getTrackDetail(trackId) {
        return this.get(`/track/${trackId}`);
    },

    /**
     * Get global and per-video statistics
     */
    getStatistics(videoName = null) {
        const params = {};
        if (videoName) params.video_name = videoName;
        return this.get('/statistics', params);
    },

    /**
     * Search tracks
     */
    search(query, videoName = null) {
        const params = { q: query };
        if (videoName) params.video_name = videoName;
        return this.get('/search', params);
    },

    /**
     * Export tracks as CSV
     */
    exportCSV(filters = {}) {
        const params = { ...filters };
        const url = new URL(this.baseURL + '/export/csv', window.location.origin);
        Object.keys(params).forEach(key => {
            if (params[key] !== null && params[key] !== undefined && params[key] !== '') {
                url.searchParams.append(key, params[key]);
            }
        });

        // Open in new tab for download
        window.open(url.toString(), '_blank');
    },

    /**
     * Get image URL
     */
    getImageURL(imagePath) {
        return `/api/image/${imagePath}`;
    }
};
