"""HTML UI for the statute viewer."""


def statute_viewer_page_html() -> str:
    """Standalone statute viewer page."""
    return """
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Statute Viewer</title>
        <style>
            body {
                font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
                max-width: 900px;
                margin: 0 auto;
                padding: 20px;
                background: #f5f5f5;
            }

            .header {
                background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                color: white;
                padding: 30px;
                border-radius: 8px;
                margin-bottom: 30px;
            }

            h1 {
                margin: 0 0 10px 0;
            }

            .search-form {
                display: flex;
                gap: 10px;
                margin-top: 20px;
            }

            .search-form input {
                flex: 1;
                padding: 10px;
                border: none;
                border-radius: 4px;
            }

            @media (max-width: 600px) {
                .search-form { flex-wrap: wrap; }
                .search-form input { flex: 1 1 100%; min-width: 0; min-height: 44px; font-size: 16px; }
                .search-form button { flex: 1 1 100%; min-height: 44px; }
            }

            .search-form button {
                padding: 10px 20px;
                background: white;
                color: #667eea;
                border: none;
                border-radius: 4px;
                cursor: pointer;
                font-weight: bold;
            }

            .content {
                background: white;
                padding: 30px;
                border-radius: 8px;
                min-height: 400px;
            }

            .statute {
                background: #f8f9fa;
                padding: 20px;
                border-radius: 4px;
                margin-bottom: 20px;
                border-left: 4px solid #667eea;
            }

            .statute-title {
                font-weight: bold;
                color: #667eea;
                margin-bottom: 10px;
            }

            .statute-section {
                margin: 15px 0;
                padding: 10px;
                background: white;
                border-radius: 3px;
            }
        </style>
    </head>
    <body>
        <div class="header">
            <h1>Canadian Statute Viewer</h1>
            <p>View federal statutes and regulations with point-in-time versioning</p>
            <div class="search-form">
                <input type="text" id="statute-code" placeholder="E.g., IRPA, IRPR, CA..." />
                <input type="date" id="statute-date" />
                <button onclick="searchStatute()">View Statute</button>
            </div>
        </div>

        <div class="content" id="content">
            <p>Enter a statute code and optional date to view the statute text.</p>
        </div>

        <script>
            const contentDiv = document.getElementById('content');

            function searchStatute() {
                const code = document.getElementById('statute-code').value.toUpperCase();
                const date = document.getElementById('statute-date').value;

                if (!code) {
                    contentDiv.innerHTML = '<p style="color: red;">Please enter a statute code</p>';
                    return;
                }

                fetchStatute(code, date);
            }

            async function fetchStatute(code, date) {
                contentDiv.innerHTML = '<p>Loading...</p>';

                try {
                    const url = date
                        ? `/api/statutes/${code}?as_of=${date}`
                        : `/api/statutes/${code}`;

                    const metaResp = await fetch(url);
                    if (!metaResp.ok) throw new Error('Statute not found');
                    const metadata = await metaResp.json();

                    const sectionsResp = await fetch(
                        `/api/statutes/${code}/versions/${metadata.version_id}/sections`
                    );
                    if (!sectionsResp.ok) throw new Error('Sections not found');
                    const sections = await sectionsResp.json();

                    let html = `
                        <div class="statute">
                            <div class="statute-title">${metadata.title}</div>
                            <p><strong>In force:</strong> ${metadata.in_force_date}</p>
                    `;

                    sections.slice(0, 20).forEach(sec => {
                        html += `
                            <div class="statute-section">
                                <strong>${sec.section_number}</strong>
                                <p>${(sec.text || '').substring(0, 200)}...</p>
                            </div>
                        `;
                    });

                    if (sections.length > 20) {
                        html += `<p><em>Showing 20 of ${sections.length} sections</em></p>`;
                    }

                    html += '</div>';
                    contentDiv.innerHTML = html;

                } catch (error) {
                    contentDiv.innerHTML = `<p style="color: red;">Error: ${error.message}</p>`;
                }
            }

            // Allow Enter key to search
            document.getElementById('statute-code').addEventListener('keypress', (e) => {
                if (e.key === 'Enter') searchStatute();
            });
        </script>
    </body>
    </html>
    """
