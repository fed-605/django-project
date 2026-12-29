from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import CommentForm, PostForm, ProfileForm
from .models import Category, Comment, Post, User

POSTS_PER_PAGE = 10


def visible_posts(owner=None):
    conditions = Q(
        is_published=True,
        pub_date__lte=timezone.now(),
        category__is_published=True,
    )
    if owner and owner.is_authenticated:
        conditions |= Q(author=owner)
    return Post.objects.select_related(
        'author', 'location', 'category',
    ).filter(conditions)


def post_list(request, template, posts, **context):
    posts = posts.annotate(comment_count=Count('comments')).order_by(
        '-pub_date', '-pk',
    )
    page = Paginator(posts, POSTS_PER_PAGE).get_page(request.GET.get('page'))
    return render(request, template, {
        'now': timezone.now(),
        'page_obj': page,
        'post_list': page.object_list,
        **context,
    })


def index(request):
    return post_list(request, 'blog/index.html', visible_posts())


def category_posts(request, category_slug):
    category = get_object_or_404(
        Category, slug=category_slug, is_published=True,
    )
    return post_list(
        request, 'blog/category.html',
        visible_posts().filter(category=category), category=category,
    )


def profile(request, username):
    author = get_object_or_404(User, username=username)
    posts = visible_posts(request.user).filter(author=author)
    return post_list(request, 'blog/profile.html', posts, profile=author)


@login_required
def edit_profile(request):
    form = ProfileForm(
        request.POST if request.method == 'POST' else None,
        instance=request.user,
    )
    if form.is_valid():
        author = form.save()
        return redirect('blog:profile', username=author.username)
    return render(request, 'blog/user.html', {'form': form})


@login_required
def post_form(request, post_id=None):
    post = None
    if post_id is not None:
        post = get_object_or_404(Post, pk=post_id)
        if post.author_id != request.user.pk:
            return redirect('blog:post_detail', post_id=post_id)
    form = PostForm(
        request.POST if request.method == 'POST' else None,
        request.FILES or None, instance=post,
    )
    if request.method == 'POST' and form.is_valid():
        form.instance.author = request.user
        saved = form.save()
        if post_id is None:
            return redirect('blog:profile', username=request.user.username)
        return redirect('blog:post_detail', post_id=saved.pk)
    return render(request, 'blog/create.html', {'form': form, 'post': post})


@login_required
def delete_post(request, post_id):
    post = get_object_or_404(Post, pk=post_id, author=request.user)
    if request.method == 'POST':
        post.delete()
        return redirect('blog:profile', username=request.user.username)
    return render(request, 'blog/create.html', {'post': post, 'delete': True})


def post_detail(request, post_id):
    post = get_object_or_404(visible_posts(request.user), pk=post_id)
    return render(request, 'blog/detail.html', {
        'post': post,
        'comments': post.comments.select_related('author'),
        'form': CommentForm(),
    })


@login_required
@require_POST
def add_comment(request, post_id):
    post = get_object_or_404(visible_posts(request.user), pk=post_id)
    form = CommentForm(request.POST)
    if form.is_valid():
        form.instance.post = post
        form.instance.author = request.user
        form.save()
    else:
        return render(request, 'blog/detail.html', {
            'post': post, 'comments': post.comments.select_related('author'),
            'form': form,
        })
    return redirect('blog:post_detail', post_id=post_id)


@login_required
def edit_comment(request, post_id, comment_id, delete=False):
    comment = get_object_or_404(
        Comment, pk=comment_id, post_id=post_id, author=request.user,
    )
    form = CommentForm(
        request.POST if request.method == 'POST' else None, instance=comment,
    )
    if request.method == 'POST' and (delete or form.is_valid()):
        if delete:
            comment.delete()
        else:
            form.save()
        return redirect('blog:post_detail', post_id=post_id)
    return render(request, 'blog/comment.html', {
        'comment': comment, 'form': form, 'delete': delete,
    })
