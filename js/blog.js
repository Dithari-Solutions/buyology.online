/*
 * Blog page: /blog lists every post, /blog?post=<slug> shows one.
 *
 * Posts come from a static file for now. To connect the backend, point POSTS_URL at the API
 * endpoint and keep this response shape:
 *
 *   { "posts": [ { slug, title, category, excerpt, image, imageAlt, publishedAt: "YYYY-MM-DD", body: [block] } ] }
 *
 * block is one of:
 *   { "type": "paragraph", "text": "..." }
 *   { "type": "heading",   "text": "..." }
 *   { "type": "list",      "items": ["...", "..."] }
 *   { "type": "image",     "src": "...", "alt": "..." }
 *
 * Text is always inserted as text, never as HTML, so a post cannot inject scripts into the site.
 */
(function () {
    'use strict';

    var POSTS_URL = 'data/blog-posts.json';
    var SITE_URL = 'https://buyology.online';
    var WORDS_PER_MINUTE = 200;

    var root = document.getElementById('blog');
    var slug = new URLSearchParams(window.location.search).get('post');

    function el(tag, className, text) {
        var node = document.createElement(tag);
        if (className) node.className = className;
        if (text) node.textContent = text;
        return node;
    }

    function link(href, className, text) {
        var node = el('a', className, text);
        node.href = href;
        return node;
    }

    function picture(src, alt, className) {
        var img = el('img', className);
        img.src = src;
        img.alt = alt || '';
        return img;
    }

    function postUrl(post) {
        return '/blog?post=' + encodeURIComponent(post.slug);
    }

    function formatDate(value) {
        return new Date(value).toLocaleDateString('en-GB', {
            day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC'
        });
    }

    function readingTime(post) {
        var words = post.body.reduce(function (total, block) {
            var text = block.items ? block.items.join(' ') : block.text || '';
            return total + text.split(/\s+/).filter(Boolean).length;
        }, 0);
        return Math.max(1, Math.round(words / WORDS_PER_MINUTE)) + ' min read';
    }

    function meta(post) {
        var row = el('p', 'post-meta');
        row.appendChild(el('span', 'post-category', post.category));
        var date = el('time', '', formatDate(post.publishedAt));
        date.dateTime = post.publishedAt;
        row.appendChild(date);
        row.appendChild(el('span', '', readingTime(post)));
        return row;
    }

    function card(post, headingTag) {
        var item = el('li', 'post-card');
        var frame = el('div', 'post-card_media');
        var img = picture(post.image, post.imageAlt);
        img.loading = 'lazy';
        frame.appendChild(img);

        var heading = el(headingTag, 'post-card_title');
        var title = link(postUrl(post), 'post-card_link');
        title.appendChild(el('span', 'post-highlight', post.title));
        heading.appendChild(title);

        item.appendChild(frame);
        item.appendChild(meta(post));
        item.appendChild(heading);
        item.appendChild(el('p', 'post-card_excerpt', post.excerpt));
        return item;
    }

    function grid(posts, headingTag) {
        var list = el('ul', 'post-grid');
        posts.forEach(function (post) { list.appendChild(card(post, headingTag)); });
        return list;
    }

    function block(data) {
        if (data.type === 'heading') return el('h2', '', data.text);
        if (data.type === 'image') return picture(data.src, data.alt);
        if (data.type === 'list') {
            var list = el('ul');
            data.items.forEach(function (item) { list.appendChild(el('li', '', item)); });
            return list;
        }
        return el('p', '', data.text);
    }

    function show(nodes) {
        root.replaceChildren.apply(root, nodes);
        root.removeAttribute('aria-busy');
    }

    function message(title, text, action) {
        var box = el('div', 'post-message');
        box.appendChild(el('h2', '', title));
        box.appendChild(el('p', '', text));
        if (action) box.appendChild(action);
        return box;
    }

    function describePage(post) {
        var title = post.title + ' | Buyology Blog';
        var url = SITE_URL + postUrl(post);
        document.title = title;
        document.querySelector('link[rel="canonical"]').href = url;
        [
            ['meta[name="description"]', post.excerpt],
            ['meta[property="og:title"]', title],
            ['meta[property="og:description"]', post.excerpt],
            ['meta[property="og:url"]', url],
            ['meta[property="og:image"]', new URL(post.image, SITE_URL).href]
        ].forEach(function (pair) {
            document.querySelector(pair[0]).setAttribute('content', pair[1]);
        });
    }

    function showList(posts) {
        show([posts.length
            ? grid(posts, 'h2')
            : message('No articles yet', 'Our first articles are on the way. Please check back soon.')]);
    }

    function showPost(posts) {
        var post = posts.find(function (item) { return item.slug === slug; });
        document.getElementById('post-hero').hidden = true;

        if (!post) {
            show([message('We could not find this article', 'It may have been moved or removed.',
                link('/blog', 'post-button', 'See all articles'))]);
            return;
        }

        describePage(post);

        var article = el('article', 'post-article');
        article.appendChild(link('/blog', 'post-back', 'All articles'));
        article.appendChild(el('h1', 'post-article_title', post.title));
        article.appendChild(meta(post));
        article.appendChild(picture(post.image, post.imageAlt, 'post-article_cover'));
        var body = el('div', 'post-article_body');
        post.body.forEach(function (data) { body.appendChild(block(data)); });
        article.appendChild(body);

        var nodes = [article];
        var others = posts.filter(function (item) { return item !== post; }).slice(0, 2);
        if (others.length) {
            var more = el('section', 'post-more');
            more.appendChild(el('h2', 'post-more_title', 'More articles'));
            more.appendChild(grid(others, 'h3'));
            nodes.push(more);
        }
        show(nodes);
    }

    function showError() {
        var retry = el('button', 'post-button', 'Try again');
        retry.type = 'button';
        retry.addEventListener('click', function () { window.location.reload(); });
        show([message('The articles did not load', 'Please check your connection and try again.', retry)]);
    }

    fetch(POSTS_URL)
        .then(function (response) {
            if (!response.ok) throw new Error('Blog posts answered ' + response.status);
            return response.json();
        })
        .then(function (data) {
            var posts = data.posts.slice().sort(function (a, b) {
                return new Date(b.publishedAt) - new Date(a.publishedAt);
            });
            if (slug) showPost(posts); else showList(posts);
        })
        .catch(function (error) {
            console.error(error);
            showError();
        });
})();
